/*
 * ac_vk_layer.c - the Vulkan layer that reads a program's frame for AutoControl.
 *
 * A Vulkan program's frames cannot be read by wrapping an export: it calls the driver through function
 * pointers it asked the loader for. The loader's own way in is a layer, so AutoControl enables this one
 * (VK_LAYER_AUTOCONTROL_frame_hook, manifest ac_vk_layer_x64.json) for the programs a background
 * desktop session launches, through the loader's environment (VK_ADD_LAYER_PATH and the lists of
 * layers to enable), and for no other program.
 *
 * It keeps track of which window each swap chain shows (vkCreateWin32SurfaceKHR, vkCreateSwapchainKHR,
 * which also adds TRANSFER_SRC to the images' usage where the surface allows it) and which device and
 * queue family each queue has. When AutoControl asks for a frame of a window (the section of
 * ac_frame_shared.h, opened once it exists), vkQueuePresentKHR copies the image being presented into a
 * host-visible buffer on the presenting queue, after the semaphores the program presents with, and
 * presents with a semaphore of its own that the copy signals.
 */
#define WIN32_LEAN_AND_MEAN
#define VK_USE_PLATFORM_WIN32_KHR
#define VK_NO_PROTOTYPES
#include <windows.h>
#include "vulkan/include/vulkan/vulkan.h"
#include "vulkan/include/vulkan/vk_layer.h"
#include "ac_frame_shared.h"
#include "ac_frame_convert.h"

#define LAYER_EXPORT /* exported by name through the linker (scripts/build_frame_hook.py) */
#define MAX_INSTANCES 8
#define MAX_DEVICES 8
#define MAX_RECORDS 64
#define MAX_IMAGES 16
#define MAX_WAITS 16
#define SEMAPHORE_RING 4
#define SECTION_RETRY_MS 250
#define COPY_WAIT_NS 2000000000ULL

typedef struct {
    void *key;                              /* the instance's dispatch table: physical devices share it */
    VkInstance instance;
    PFN_vkGetInstanceProcAddr next;
    PFN_vkDestroyInstance destroy;
    PFN_vkCreateWin32SurfaceKHR create_surface;
    PFN_vkGetPhysicalDeviceMemoryProperties memory_properties;
    PFN_vkGetPhysicalDeviceSurfaceCapabilitiesKHR surface_capabilities;
} Instance;

typedef struct {
    void *key;                              /* the device's dispatch table: its queues share it */
    VkDevice device;
    VkPhysicalDevice physical;
    PFN_vkSetDeviceLoaderData set_loader_data;
    Instance *instance;
    PFN_vkGetDeviceProcAddr next;
    VkPhysicalDeviceMemoryProperties memory;
    PFN_vkDestroyDevice destroy;
    PFN_vkGetDeviceQueue get_queue;
    PFN_vkGetDeviceQueue2 get_queue2;
    PFN_vkCreateSwapchainKHR create_swapchain;
    PFN_vkDestroySwapchainKHR destroy_swapchain;
    PFN_vkGetSwapchainImagesKHR swapchain_images;
    PFN_vkQueuePresentKHR present;
    PFN_vkCreateCommandPool create_pool;
    PFN_vkDestroyCommandPool destroy_pool;
    PFN_vkResetCommandPool reset_pool;
    PFN_vkAllocateCommandBuffers allocate_commands;
    PFN_vkBeginCommandBuffer begin;
    PFN_vkEndCommandBuffer end;
    PFN_vkCmdPipelineBarrier barrier;
    PFN_vkCmdCopyImageToBuffer copy;
    PFN_vkQueueSubmit submit;
    PFN_vkCreateFence create_fence;
    PFN_vkDestroyFence destroy_fence;
    PFN_vkResetFences reset_fences;
    PFN_vkWaitForFences wait_fences;
    PFN_vkCreateSemaphore create_semaphore;
    PFN_vkDestroySemaphore destroy_semaphore;
    PFN_vkCreateBuffer create_buffer;
    PFN_vkDestroyBuffer destroy_buffer;
    PFN_vkGetBufferMemoryRequirements buffer_requirements;
    PFN_vkAllocateMemory allocate_memory;
    PFN_vkFreeMemory free_memory;
    PFN_vkBindBufferMemory bind_memory;
    PFN_vkMapMemory map;
    PFN_vkUnmapMemory unmap;
    /* what a copy needs, made at the first one */
    uint32_t pool_family;
    VkCommandPool pool;
    VkCommandBuffer commands;
    VkFence fence;
    VkSemaphore semaphores[SEMAPHORE_RING];
    uint32_t next_semaphore;
    VkBuffer buffer;
    VkDeviceMemory buffer_memory;
    VkDeviceSize buffer_size;
} Device;

typedef struct {
    uint64_t handle;
    void *owner;                            /* Device* for queues and swap chains */
    HWND window;
    uint32_t family;
    VkFormat format;
    VkColorSpaceKHR space;
    VkExtent2D extent;
    BOOL readable;                          /* the images can be copied from */
} Record;

static Instance g_instances[MAX_INSTANCES];
static Device g_devices[MAX_DEVICES];
static Record g_surfaces[MAX_RECORDS], g_swapchains[MAX_RECORDS], g_queues[MAX_RECORDS];
static SRWLOCK g_lock = SRWLOCK_INIT;
static CRITICAL_SECTION g_copy_lock;
static FrameHeader *g_header;
static ULONGLONG g_section_tried;

static void *dispatch_key(const void *handle)
{
    return *(void *const *)handle;
}

/* ---- tables -------------------------------------------------------------------------------- */

static Instance *instance_of(const void *dispatchable)
{
    int index;
    void *key = dispatch_key(dispatchable);
    for (index = 0; index < MAX_INSTANCES; index++) {
        if (g_instances[index].key == key) {
            return &g_instances[index];
        }
    }
    return NULL;
}

/* The device a queue belongs to, by the dispatch table they share. */
static Device *device_of_queue(VkQueue queue)
{
    int index;
    void *key = dispatch_key(queue);
    for (index = 0; index < MAX_DEVICES; index++) {
        if (g_devices[index].key == key && g_devices[index].device != VK_NULL_HANDLE) {
            return &g_devices[index];
        }
    }
    return NULL;
}

static Device *device_of(VkDevice device)
{
    int index;
    for (index = 0; index < MAX_DEVICES; index++) {
        if (g_devices[index].device == device) {
            return &g_devices[index];
        }
    }
    return NULL;
}

/* Put a record in a table, over the one with the same handle, else in a free slot, else the oldest. */
static void remember(Record *table, const Record *record)
{
    int index, free_slot = -1;
    AcquireSRWLockExclusive(&g_lock);
    for (index = 0; index < MAX_RECORDS; index++) {
        if (table[index].handle == record->handle) {
            free_slot = index;
            break;
        }
        if (table[index].handle == 0 && free_slot < 0) {
            free_slot = index;
        }
    }
    if (free_slot < 0) {
        MoveMemory(&table[0], &table[1], sizeof(Record) * (MAX_RECORDS - 1));
        free_slot = MAX_RECORDS - 1;
    }
    table[free_slot] = *record;
    ReleaseSRWLockExclusive(&g_lock);
}

static BOOL recall(const Record *table, uint64_t handle, Record *found)
{
    int index;
    BOOL known = FALSE;
    AcquireSRWLockShared(&g_lock);
    for (index = 0; index < MAX_RECORDS && !known; index++) {
        if (table[index].handle == handle && handle != 0) {
            *found = table[index];
            known = TRUE;
        }
    }
    ReleaseSRWLockShared(&g_lock);
    return known;
}

static void forget(Record *table, uint64_t handle)
{
    int index;
    AcquireSRWLockExclusive(&g_lock);
    for (index = 0; index < MAX_RECORDS; index++) {
        if (table[index].handle == handle) {
            ZeroMemory(&table[index], sizeof(Record));
        }
    }
    ReleaseSRWLockExclusive(&g_lock);
}

/* ---- instance ------------------------------------------------------------------------------ */

static VkLayerInstanceCreateInfo *instance_link(const VkInstanceCreateInfo *info)
{
    VkLayerInstanceCreateInfo *link = (VkLayerInstanceCreateInfo *)info->pNext;
    while (link != NULL && !(link->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO
                             && link->function == VK_LAYER_LINK_INFO)) {
        link = (VkLayerInstanceCreateInfo *)link->pNext;
    }
    return link;
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_create_instance(const VkInstanceCreateInfo *info,
                                                          const VkAllocationCallbacks *allocator,
                                                          VkInstance *instance)
{
    VkLayerInstanceCreateInfo *link = instance_link(info);
    PFN_vkGetInstanceProcAddr next;
    PFN_vkCreateInstance create;
    VkResult result;
    int index;
    if (link == NULL) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    next = link->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    link->u.pLayerInfo = link->u.pLayerInfo->pNext;
    create = (PFN_vkCreateInstance)next(VK_NULL_HANDLE, "vkCreateInstance");
    result = create(info, allocator, instance);
    if (result != VK_SUCCESS) {
        return result;
    }
    AcquireSRWLockExclusive(&g_lock);
    for (index = 0; index < MAX_INSTANCES; index++) {
        if (g_instances[index].key == NULL) {
            Instance *slot = &g_instances[index];
            slot->key = dispatch_key(*instance);
            slot->instance = *instance;
            slot->next = next;
            slot->destroy = (PFN_vkDestroyInstance)next(*instance, "vkDestroyInstance");
            slot->create_surface = (PFN_vkCreateWin32SurfaceKHR)next(*instance, "vkCreateWin32SurfaceKHR");
            slot->memory_properties = (PFN_vkGetPhysicalDeviceMemoryProperties)next(
                *instance, "vkGetPhysicalDeviceMemoryProperties");
            slot->surface_capabilities = (PFN_vkGetPhysicalDeviceSurfaceCapabilitiesKHR)next(
                *instance, "vkGetPhysicalDeviceSurfaceCapabilitiesKHR");
            break;
        }
    }
    ReleaseSRWLockExclusive(&g_lock);
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL layer_destroy_instance(VkInstance instance, const VkAllocationCallbacks *allocator)
{
    Instance *known = instance_of(instance);
    PFN_vkDestroyInstance destroy;
    if (known == NULL) {
        return;
    }
    destroy = known->destroy;
    AcquireSRWLockExclusive(&g_lock);
    ZeroMemory(known, sizeof(Instance));
    ReleaseSRWLockExclusive(&g_lock);
    destroy(instance, allocator);
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_create_surface(VkInstance instance,
                                                         const VkWin32SurfaceCreateInfoKHR *info,
                                                         const VkAllocationCallbacks *allocator,
                                                         VkSurfaceKHR *surface)
{
    Instance *known = instance_of(instance);
    VkResult result;
    Record record;
    if (known == NULL || known->create_surface == NULL) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    result = known->create_surface(instance, info, allocator, surface);
    if (result == VK_SUCCESS) {
        ZeroMemory(&record, sizeof(record));
        record.handle = (uint64_t)*surface;
        record.window = info->hwnd;
        remember(g_surfaces, &record);
    }
    return result;
}

/* ---- device -------------------------------------------------------------------------------- */

static VkLayerDeviceCreateInfo *device_link(const VkDeviceCreateInfo *info, VkLayerFunction function)
{
    VkLayerDeviceCreateInfo *link = (VkLayerDeviceCreateInfo *)info->pNext;
    while (link != NULL && !(link->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO
                             && link->function == function)) {
        link = (VkLayerDeviceCreateInfo *)link->pNext;
    }
    return link;
}

static void load_device(Device *slot)
{
    slot->destroy = (PFN_vkDestroyDevice)slot->next(slot->device, "vkDestroyDevice");
    slot->get_queue = (PFN_vkGetDeviceQueue)slot->next(slot->device, "vkGetDeviceQueue");
    slot->get_queue2 = (PFN_vkGetDeviceQueue2)slot->next(slot->device, "vkGetDeviceQueue2");
    slot->create_swapchain = (PFN_vkCreateSwapchainKHR)slot->next(slot->device, "vkCreateSwapchainKHR");
    slot->destroy_swapchain = (PFN_vkDestroySwapchainKHR)slot->next(slot->device, "vkDestroySwapchainKHR");
    slot->swapchain_images = (PFN_vkGetSwapchainImagesKHR)slot->next(slot->device, "vkGetSwapchainImagesKHR");
    slot->present = (PFN_vkQueuePresentKHR)slot->next(slot->device, "vkQueuePresentKHR");
    slot->create_pool = (PFN_vkCreateCommandPool)slot->next(slot->device, "vkCreateCommandPool");
    slot->destroy_pool = (PFN_vkDestroyCommandPool)slot->next(slot->device, "vkDestroyCommandPool");
    slot->reset_pool = (PFN_vkResetCommandPool)slot->next(slot->device, "vkResetCommandPool");
    slot->allocate_commands = (PFN_vkAllocateCommandBuffers)slot->next(slot->device, "vkAllocateCommandBuffers");
    slot->begin = (PFN_vkBeginCommandBuffer)slot->next(slot->device, "vkBeginCommandBuffer");
    slot->end = (PFN_vkEndCommandBuffer)slot->next(slot->device, "vkEndCommandBuffer");
    slot->barrier = (PFN_vkCmdPipelineBarrier)slot->next(slot->device, "vkCmdPipelineBarrier");
    slot->copy = (PFN_vkCmdCopyImageToBuffer)slot->next(slot->device, "vkCmdCopyImageToBuffer");
    slot->submit = (PFN_vkQueueSubmit)slot->next(slot->device, "vkQueueSubmit");
    slot->create_fence = (PFN_vkCreateFence)slot->next(slot->device, "vkCreateFence");
    slot->destroy_fence = (PFN_vkDestroyFence)slot->next(slot->device, "vkDestroyFence");
    slot->reset_fences = (PFN_vkResetFences)slot->next(slot->device, "vkResetFences");
    slot->wait_fences = (PFN_vkWaitForFences)slot->next(slot->device, "vkWaitForFences");
    slot->create_semaphore = (PFN_vkCreateSemaphore)slot->next(slot->device, "vkCreateSemaphore");
    slot->destroy_semaphore = (PFN_vkDestroySemaphore)slot->next(slot->device, "vkDestroySemaphore");
    slot->create_buffer = (PFN_vkCreateBuffer)slot->next(slot->device, "vkCreateBuffer");
    slot->destroy_buffer = (PFN_vkDestroyBuffer)slot->next(slot->device, "vkDestroyBuffer");
    slot->buffer_requirements = (PFN_vkGetBufferMemoryRequirements)slot->next(slot->device,
                                                                              "vkGetBufferMemoryRequirements");
    slot->allocate_memory = (PFN_vkAllocateMemory)slot->next(slot->device, "vkAllocateMemory");
    slot->free_memory = (PFN_vkFreeMemory)slot->next(slot->device, "vkFreeMemory");
    slot->bind_memory = (PFN_vkBindBufferMemory)slot->next(slot->device, "vkBindBufferMemory");
    slot->map = (PFN_vkMapMemory)slot->next(slot->device, "vkMapMemory");
    slot->unmap = (PFN_vkUnmapMemory)slot->next(slot->device, "vkUnmapMemory");
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_create_device(VkPhysicalDevice physical, const VkDeviceCreateInfo *info,
                                                        const VkAllocationCallbacks *allocator, VkDevice *device)
{
    VkLayerDeviceCreateInfo *link = device_link(info, VK_LAYER_LINK_INFO);
    VkLayerDeviceCreateInfo *callback = device_link(info, VK_LOADER_DATA_CALLBACK);
    Instance *instance = instance_of(physical);
    PFN_vkGetInstanceProcAddr next_instance;
    PFN_vkGetDeviceProcAddr next_device;
    PFN_vkCreateDevice create;
    VkResult result;
    int index;
    if (link == NULL || instance == NULL) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    next_instance = link->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    next_device = link->u.pLayerInfo->pfnNextGetDeviceProcAddr;
    link->u.pLayerInfo = link->u.pLayerInfo->pNext;
    create = (PFN_vkCreateDevice)next_instance(instance->instance, "vkCreateDevice");
    result = create(physical, info, allocator, device);
    if (result != VK_SUCCESS) {
        return result;
    }
    AcquireSRWLockExclusive(&g_lock);
    for (index = 0; index < MAX_DEVICES; index++) {
        if (g_devices[index].device == VK_NULL_HANDLE) {
            Device *slot = &g_devices[index];
            ZeroMemory(slot, sizeof(Device));
            slot->key = dispatch_key(*device);
            slot->device = *device;
            slot->physical = physical;
            slot->set_loader_data = callback != NULL ? callback->u.pfnSetDeviceLoaderData : NULL;
            slot->instance = instance;
            slot->next = next_device;
            load_device(slot);
            if (instance->memory_properties != NULL) {
                instance->memory_properties(physical, &slot->memory);
            }
            break;
        }
    }
    ReleaseSRWLockExclusive(&g_lock);
    return VK_SUCCESS;
}

static void release_copy_objects(Device *known)
{
    uint32_t index;
    if (known->pool != VK_NULL_HANDLE) {
        known->destroy_pool(known->device, known->pool, NULL);
    }
    if (known->fence != VK_NULL_HANDLE) {
        known->destroy_fence(known->device, known->fence, NULL);
    }
    for (index = 0; index < SEMAPHORE_RING; index++) {
        if (known->semaphores[index] != VK_NULL_HANDLE) {
            known->destroy_semaphore(known->device, known->semaphores[index], NULL);
        }
    }
    if (known->buffer != VK_NULL_HANDLE) {
        known->destroy_buffer(known->device, known->buffer, NULL);
    }
    if (known->buffer_memory != VK_NULL_HANDLE) {
        known->free_memory(known->device, known->buffer_memory, NULL);
    }
}

static VKAPI_ATTR void VKAPI_CALL layer_destroy_device(VkDevice device, const VkAllocationCallbacks *allocator)
{
    Device *known = device_of(device);
    PFN_vkDestroyDevice destroy;
    if (known == NULL) {
        return;
    }
    EnterCriticalSection(&g_copy_lock);
    release_copy_objects(known);
    destroy = known->destroy;
    AcquireSRWLockExclusive(&g_lock);
    ZeroMemory(known, sizeof(Device));
    ReleaseSRWLockExclusive(&g_lock);
    LeaveCriticalSection(&g_copy_lock);
    destroy(device, allocator);
}

static void remember_queue(Device *known, uint32_t family, VkQueue queue)
{
    Record record;
    ZeroMemory(&record, sizeof(record));
    record.handle = (uint64_t)queue;
    record.owner = known;
    record.family = family;
    remember(g_queues, &record);
}

static VKAPI_ATTR void VKAPI_CALL layer_get_queue(VkDevice device, uint32_t family, uint32_t index, VkQueue *queue)
{
    Device *known = device_of(device);
    if (known == NULL) {
        return;
    }
    known->get_queue(device, family, index, queue);
    remember_queue(known, family, *queue);
}

static VKAPI_ATTR void VKAPI_CALL layer_get_queue2(VkDevice device, const VkDeviceQueueInfo2 *info, VkQueue *queue)
{
    Device *known = device_of(device);
    if (known == NULL || known->get_queue2 == NULL) {
        return;
    }
    known->get_queue2(device, info, queue);
    remember_queue(known, info->queueFamilyIndex, *queue);
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_create_swapchain(VkDevice device, const VkSwapchainCreateInfoKHR *info,
                                                           const VkAllocationCallbacks *allocator,
                                                           VkSwapchainKHR *swapchain)
{
    Device *known = device_of(device);
    VkSwapchainCreateInfoKHR readable = *info;
    VkSurfaceCapabilitiesKHR capabilities;
    Record surface, record;
    VkResult result;
    if (known == NULL) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    if (known->instance->surface_capabilities != NULL
        && known->instance->surface_capabilities(known->physical, info->surface, &capabilities) == VK_SUCCESS
        && (capabilities.supportedUsageFlags & VK_IMAGE_USAGE_TRANSFER_SRC_BIT) != 0) {
        readable.imageUsage |= VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
    }
    result = known->create_swapchain(device, &readable, allocator, swapchain);
    if (result != VK_SUCCESS) {
        return result;
    }
    ZeroMemory(&record, sizeof(record));
    record.handle = (uint64_t)*swapchain;
    record.owner = known;
    record.format = info->imageFormat;
    record.space = info->imageColorSpace;
    record.extent = info->imageExtent;
    record.readable = (readable.imageUsage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT) != 0
        && info->imageArrayLayers == 1;
    if (recall(g_surfaces, (uint64_t)info->surface, &surface)) {
        record.window = surface.window;
    }
    remember(g_swapchains, &record);
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL layer_destroy_swapchain(VkDevice device, VkSwapchainKHR swapchain,
                                                        const VkAllocationCallbacks *allocator)
{
    Device *known = device_of(device);
    forget(g_swapchains, (uint64_t)swapchain);
    if (known != NULL) {
        known->destroy_swapchain(device, swapchain, allocator);
    }
}

/* ---- the copy ------------------------------------------------------------------------------ */

/* How a swap chain format's pixels are read; FALSE for a format that is not. */
static BOOL vk_kind(VkFormat format, PixelKind *kind)
{
    switch (format) {
    case VK_FORMAT_B8G8R8A8_UNORM:
    case VK_FORMAT_B8G8R8A8_SRGB:
        *kind = PIXELS_BGRA8;
        return TRUE;
    case VK_FORMAT_R8G8B8A8_UNORM:
    case VK_FORMAT_R8G8B8A8_SRGB:
    case VK_FORMAT_A8B8G8R8_UNORM_PACK32:
    case VK_FORMAT_A8B8G8R8_SRGB_PACK32:
        *kind = PIXELS_RGBA8;
        return TRUE;
    case VK_FORMAT_A2B10G10R10_UNORM_PACK32:
        *kind = PIXELS_RGB10A2;
        return TRUE;
    case VK_FORMAT_A2R10G10B10_UNORM_PACK32:
        *kind = PIXELS_BGR10A2;
        return TRUE;
    case VK_FORMAT_R16G16B16A16_SFLOAT:
        *kind = PIXELS_RGBA16F;
        return TRUE;
    default:
        return FALSE;
    }
}

/* How a swap chain's values are encoded, from the colour space it was made with. */
static Curve vk_curve(VkColorSpaceKHR space, PixelKind kind)
{
    if (space == VK_COLOR_SPACE_HDR10_ST2084_EXT) {
        return CURVE_PQ;
    }
    if (space == VK_COLOR_SPACE_EXTENDED_SRGB_LINEAR_EXT || kind == PIXELS_RGBA16F) {
        return CURVE_LINEAR;
    }
    return CURVE_SDR;
}

static BOOL memory_type(const Device *known, uint32_t allowed, uint32_t *type)
{
    const VkMemoryPropertyFlags wanted_flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT
        | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t index;
    for (index = 0; index < known->memory.memoryTypeCount; index++) {
        if ((allowed & (1u << index)) != 0
            && (known->memory.memoryTypes[index].propertyFlags & wanted_flags) == wanted_flags) {
            *type = index;
            return TRUE;
        }
    }
    return FALSE;
}

/* A host-visible buffer of at least `size` bytes, kept for the next copy. */
static BOOL ensure_buffer(Device *known, VkDeviceSize size)
{
    VkBufferCreateInfo info;
    VkMemoryRequirements requirements;
    VkMemoryAllocateInfo allocation;
    uint32_t type;
    if (known->buffer != VK_NULL_HANDLE && known->buffer_size >= size) {
        return TRUE;
    }
    if (known->buffer != VK_NULL_HANDLE) {
        known->destroy_buffer(known->device, known->buffer, NULL);
        known->free_memory(known->device, known->buffer_memory, NULL);
        known->buffer = VK_NULL_HANDLE;
        known->buffer_memory = VK_NULL_HANDLE;
    }
    ZeroMemory(&info, sizeof(info));
    info.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
    info.size = size;
    info.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    info.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    if (known->create_buffer(known->device, &info, NULL, &known->buffer) != VK_SUCCESS) {
        known->buffer = VK_NULL_HANDLE;
        return FALSE;
    }
    known->buffer_requirements(known->device, known->buffer, &requirements);
    ZeroMemory(&allocation, sizeof(allocation));
    allocation.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    allocation.allocationSize = requirements.size;
    if (!memory_type(known, requirements.memoryTypeBits, &type)) {
        return FALSE;
    }
    allocation.memoryTypeIndex = type;
    if (known->allocate_memory(known->device, &allocation, NULL, &known->buffer_memory) != VK_SUCCESS
        || known->bind_memory(known->device, known->buffer, known->buffer_memory, 0) != VK_SUCCESS) {
        return FALSE;
    }
    known->buffer_size = size;
    return TRUE;
}

/* The pool, command buffer, fence and semaphores for copies on one queue family. */
static BOOL ensure_objects(Device *known, uint32_t family)
{
    VkCommandPoolCreateInfo pool;
    VkCommandBufferAllocateInfo commands;
    VkFenceCreateInfo fence;
    VkSemaphoreCreateInfo semaphore;
    uint32_t index;
    if (known->pool != VK_NULL_HANDLE && known->pool_family == family) {
        return TRUE;
    }
    if (known->pool != VK_NULL_HANDLE) {
        known->destroy_pool(known->device, known->pool, NULL);
        known->pool = VK_NULL_HANDLE;
    }
    ZeroMemory(&pool, sizeof(pool));
    pool.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    pool.queueFamilyIndex = family;
    if (known->create_pool(known->device, &pool, NULL, &known->pool) != VK_SUCCESS) {
        known->pool = VK_NULL_HANDLE;
        return FALSE;
    }
    known->pool_family = family;
    ZeroMemory(&commands, sizeof(commands));
    commands.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    commands.commandPool = known->pool;
    commands.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    commands.commandBufferCount = 1;
    if (known->allocate_commands(known->device, &commands, &known->commands) != VK_SUCCESS) {
        return FALSE;
    }
    /* A dispatchable object the layer makes itself is given the loader's data as the loader would. */
    if (known->set_loader_data != NULL) {
        known->set_loader_data(known->device, known->commands);
    } else {
        *(void **)known->commands = dispatch_key(known->device);
    }
    ZeroMemory(&fence, sizeof(fence));
    fence.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO;
    if (known->fence == VK_NULL_HANDLE && known->create_fence(known->device, &fence, NULL, &known->fence) != VK_SUCCESS) {
        known->fence = VK_NULL_HANDLE;
        return FALSE;
    }
    ZeroMemory(&semaphore, sizeof(semaphore));
    semaphore.sType = VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO;
    for (index = 0; index < SEMAPHORE_RING; index++) {
        if (known->semaphores[index] == VK_NULL_HANDLE
            && known->create_semaphore(known->device, &semaphore, NULL, &known->semaphores[index]) != VK_SUCCESS) {
            known->semaphores[index] = VK_NULL_HANDLE;
            return FALSE;
        }
    }
    return TRUE;
}

static void image_barrier(Device *known, VkImage image, VkImageLayout from, VkImageLayout to, VkAccessFlags source,
                          VkAccessFlags target, VkPipelineStageFlags after)
{
    VkImageMemoryBarrier barrier;
    ZeroMemory(&barrier, sizeof(barrier));
    barrier.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
    barrier.srcAccessMask = source;
    barrier.dstAccessMask = target;
    barrier.oldLayout = from;
    barrier.newLayout = to;
    barrier.srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
    barrier.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
    barrier.image = image;
    barrier.subresourceRange.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    barrier.subresourceRange.levelCount = 1;
    barrier.subresourceRange.layerCount = 1;
    known->barrier(known->commands, VK_PIPELINE_STAGE_TRANSFER_BIT, after, 0, 0, NULL, 0, NULL, 1, &barrier);
}

static void record_copy(Device *known, VkImage image, VkExtent2D extent)
{
    VkCommandBufferBeginInfo begin;
    VkBufferImageCopy region;
    ZeroMemory(&begin, sizeof(begin));
    begin.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    begin.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    known->begin(known->commands, &begin);
    image_barrier(known, image, VK_IMAGE_LAYOUT_PRESENT_SRC_KHR, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 0,
                  VK_ACCESS_TRANSFER_READ_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT);
    ZeroMemory(&region, sizeof(region));
    region.imageSubresource.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    region.imageSubresource.layerCount = 1;
    region.imageExtent.width = extent.width;
    region.imageExtent.height = extent.height;
    region.imageExtent.depth = 1;
    known->copy(known->commands, image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, known->buffer, 1, &region);
    image_barrier(known, image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, VK_IMAGE_LAYOUT_PRESENT_SRC_KHR,
                  VK_ACCESS_TRANSFER_READ_BIT, 0, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT);
    known->end(known->commands);
}

/* Copy one presented image after the program's semaphores; *signal is what the present then waits on. */
static LONG copy_image(Device *known, VkQueue queue, uint32_t family, const VkPresentInfoKHR *present,
                       VkImage image, const Record *target, VkSemaphore *signal)
{
    VkPipelineStageFlags stages[MAX_WAITS];
    VkSubmitInfo submit;
    VkExtent2D extent = target->extent;
    PixelKind kind = PIXELS_BGRA8;
    UINT pixel_bytes;
    VkDeviceSize size;
    vk_kind(target->format, &kind);
    pixel_bytes = ac_pixel_bytes(kind);
    size = (VkDeviceSize)extent.width * extent.height * pixel_bytes;
    void *data;
    uint32_t index;
    if (present->waitSemaphoreCount > MAX_WAITS || !ensure_objects(known, family) || !ensure_buffer(known, size)) {
        return STATUS_FAILED;
    }
    for (index = 0; index < present->waitSemaphoreCount; index++) {
        stages[index] = VK_PIPELINE_STAGE_TRANSFER_BIT;
    }
    known->reset_pool(known->device, known->pool, 0);
    record_copy(known, image, extent);
    *signal = known->semaphores[known->next_semaphore];
    known->next_semaphore = (known->next_semaphore + 1) % SEMAPHORE_RING;
    ZeroMemory(&submit, sizeof(submit));
    submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    submit.waitSemaphoreCount = present->waitSemaphoreCount;
    submit.pWaitSemaphores = present->pWaitSemaphores;
    submit.pWaitDstStageMask = stages;
    submit.commandBufferCount = 1;
    submit.pCommandBuffers = &known->commands;
    submit.signalSemaphoreCount = 1;
    submit.pSignalSemaphores = signal;
    known->reset_fences(known->device, 1, &known->fence);
    if (known->submit(queue, 1, &submit, known->fence) != VK_SUCCESS) {
        *signal = VK_NULL_HANDLE;
        return STATUS_FAILED;
    }
    if (known->wait_fences(known->device, 1, &known->fence, VK_TRUE, COPY_WAIT_NS) != VK_SUCCESS
        || !ac_room(g_header, (SIZE_T)extent.width * extent.height * 4)
        || known->map(known->device, known->buffer_memory, 0, size, 0, &data) != VK_SUCCESS) {
        return STATUS_FAILED;
    }
    ac_convert_rows(ac_pixels(g_header), (const BYTE *)data, (SIZE_T)extent.width * pixel_bytes, extent.width,
                    extent.height, kind, vk_curve(target->space, kind));
    known->unmap(known->device, known->buffer_memory);
    return STATUS_OK;
}

/* Serve an open request from one of the swap chains presented; the semaphore to present with, if any. */
static VkSemaphore serve(VkQueue queue, const VkPresentInfoKHR *present)
{
    Record target, presenter;
    VkImage images[MAX_IMAGES];
    uint32_t index, count = MAX_IMAGES;
    VkSemaphore signal = VK_NULL_HANDLE;
    PixelKind kind;
    LONG status;
    Device *known;
    if (!recall(g_queues, (uint64_t)queue, &presenter)) {
        return VK_NULL_HANDLE;
    }
    known = (Device *)presenter.owner;
    for (index = 0; index < present->swapchainCount; index++) {
        if (!recall(g_swapchains, (uint64_t)present->pSwapchains[index], &target)
            || !ac_wanted(g_header, target.window) || !ac_claim(g_header)) {
            continue;
        }
        if (!vk_kind(target.format, &kind) || !target.readable || !ac_fits(target.extent.width, target.extent.height)
            || known->swapchain_images(known->device, present->pSwapchains[index], &count, images) < 0
            || present->pImageIndices[index] >= count) {
            ac_publish(g_header, 0, 0, 0, 0, STATUS_UNSUPPORTED);
            return VK_NULL_HANDLE;
        }
        status = copy_image(known, queue, presenter.family, present, images[present->pImageIndices[index]],
                            &target, &signal);
        ac_publish(g_header, status == STATUS_OK ? (LONG)target.extent.width : 0,
                   status == STATUS_OK ? (LONG)target.extent.height : 0, FORMAT_BGRA, 0, status);
        return signal;
    }
    return VK_NULL_HANDLE;
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_present(VkQueue queue, const VkPresentInfoKHR *present)
{
    Device *known = device_of_queue(queue);
    VkPresentInfoKHR changed;
    VkSemaphore signal = VK_NULL_HANDLE;
    ULONGLONG now = GetTickCount64();
    if (known == NULL) {
        return VK_ERROR_DEVICE_LOST;        /* never: every device of the program went through the layer */
    }
    if (g_header == NULL && now - g_section_tried >= SECTION_RETRY_MS) {
        g_section_tried = now;
        g_header = ac_open_section();
    }
    if (g_header != NULL && g_header->request != g_header->served) {
        EnterCriticalSection(&g_copy_lock);
        signal = serve(queue, present);
        LeaveCriticalSection(&g_copy_lock);
    }
    if (signal == VK_NULL_HANDLE) {
        return known->present(queue, present);
    }
    changed = *present;
    changed.waitSemaphoreCount = 1;         /* the copy waited for the program's own */
    changed.pWaitSemaphores = &signal;
    return known->present(queue, &changed);
}

/* ---- entry points -------------------------------------------------------------------------- */

static PFN_vkVoidFunction device_function(const char *name)
{
    static const struct { const char *name; PFN_vkVoidFunction function; } table[] = {
        {"vkDestroyDevice", (PFN_vkVoidFunction)layer_destroy_device},
        {"vkGetDeviceQueue", (PFN_vkVoidFunction)layer_get_queue},
        {"vkGetDeviceQueue2", (PFN_vkVoidFunction)layer_get_queue2},
        {"vkCreateSwapchainKHR", (PFN_vkVoidFunction)layer_create_swapchain},
        {"vkDestroySwapchainKHR", (PFN_vkVoidFunction)layer_destroy_swapchain},
        {"vkQueuePresentKHR", (PFN_vkVoidFunction)layer_present},
    };
    size_t index;
    for (index = 0; index < sizeof(table) / sizeof(table[0]); index++) {
        if (lstrcmpA(name, table[index].name) == 0) {
            return table[index].function;
        }
    }
    return NULL;
}

LAYER_EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(VkDevice device, const char *name);

LAYER_EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(VkInstance instance, const char *name)
{
    PFN_vkVoidFunction ours = device_function(name);
    Instance *known;
    if (lstrcmpA(name, "vkGetInstanceProcAddr") == 0) {
        return (PFN_vkVoidFunction)vkGetInstanceProcAddr;
    }
    if (lstrcmpA(name, "vkGetDeviceProcAddr") == 0) {
        return (PFN_vkVoidFunction)vkGetDeviceProcAddr;
    }
    if (lstrcmpA(name, "vkCreateInstance") == 0) {
        return (PFN_vkVoidFunction)layer_create_instance;
    }
    if (lstrcmpA(name, "vkDestroyInstance") == 0) {
        return (PFN_vkVoidFunction)layer_destroy_instance;
    }
    if (lstrcmpA(name, "vkCreateDevice") == 0) {
        return (PFN_vkVoidFunction)layer_create_device;
    }
    if (lstrcmpA(name, "vkCreateWin32SurfaceKHR") == 0) {
        return (PFN_vkVoidFunction)layer_create_surface;
    }
    if (ours != NULL) {
        return ours;
    }
    known = instance != VK_NULL_HANDLE ? instance_of(instance) : NULL;
    return known != NULL ? known->next(instance, name) : NULL;
}

LAYER_EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(VkDevice device, const char *name)
{
    PFN_vkVoidFunction ours = device_function(name);
    Device *known;
    if (lstrcmpA(name, "vkGetDeviceProcAddr") == 0) {
        return (PFN_vkVoidFunction)vkGetDeviceProcAddr;
    }
    if (ours != NULL) {
        return ours;
    }
    known = device_of(device);
    return known != NULL ? known->next(device, name) : NULL;
}

LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface *version)
{
    if (version == NULL || version->sType != LAYER_NEGOTIATE_INTERFACE_STRUCT) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    if (version->loaderLayerInterfaceVersion > 2) {
        version->loaderLayerInterfaceVersion = 2;
    }
    version->pfnGetInstanceProcAddr = vkGetInstanceProcAddr;
    version->pfnGetDeviceProcAddr = vkGetDeviceProcAddr;
    version->pfnGetPhysicalDeviceProcAddr = NULL;
    return VK_SUCCESS;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(instance);
        InitializeCriticalSection(&g_copy_lock);
    }
    return TRUE;
}
