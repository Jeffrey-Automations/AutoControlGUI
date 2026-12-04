/* vk_clear <title> <seconds> [<format>]: a window cleared by Vulkan to (25, g, 153) in sRGB, g changing each
   frame. format: 0 B8G8R8A8 (default), 1 A2B10G10R10 SDR, 2 A2B10G10R10 HDR10, 3 R16G16B16A16 float
   extended linear sRGB; exits 6 where the surface offers no such format. Functions come from
   vkGetDeviceProcAddr, as most programs get them, so nothing goes through the loader's exports.
   A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#define VK_USE_PLATFORM_WIN32_KHR
#define VK_NO_PROTOTYPES
#include <windows.h>
#include <stdlib.h>
#include <vulkan/vulkan.h>
#include "gpu_colour.h"
#define NO_FORMAT 6
static const VkFormat FORMATS[4] = {VK_FORMAT_B8G8R8A8_UNORM, VK_FORMAT_A2B10G10R10_UNORM_PACK32,
                                    VK_FORMAT_A2B10G10R10_UNORM_PACK32, VK_FORMAT_R16G16B16A16_SFLOAT};
static const VkColorSpaceKHR SPACES[4] = {VK_COLOR_SPACE_SRGB_NONLINEAR_KHR, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR,
                                          VK_COLOR_SPACE_HDR10_ST2084_EXT, VK_COLOR_SPACE_EXTENDED_SRGB_LINEAR_EXT};
static const Encoding ENCODINGS[4] = {ENCODE_SDR, ENCODE_SDR, ENCODE_PQ, ENCODE_LINEAR};
#define I(name) PFN_##name name = (PFN_##name)gipa(inst, #name)
#define D(name) PFN_##name name = (PFN_##name)gdpa(dev, #name)
int WINAPI wWinMain(HINSTANCE hi, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc, frame = 0; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20; int format = argc > 3 ? _wtoi(argv[3]) % 4 : 0; DWORD end; MSG msg; WNDCLASSW wc = {0}; HWND hwnd;
    HMODULE lib = LoadLibraryW(L"vulkan-1.dll");
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)GetProcAddress(lib, "vkGetInstanceProcAddr");
    VkInstance inst = VK_NULL_HANDLE; VkDevice dev; VkSurfaceKHR surface; VkPhysicalDevice pds[8]; uint32_t npd = 8, family = 0, i, n;
    const char *iext[] = {"VK_KHR_surface", "VK_KHR_win32_surface", "VK_EXT_swapchain_colorspace"}; const char *dext[] = {"VK_KHR_swapchain"};
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO}; VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    VkWin32SurfaceCreateInfoKHR sci = {VK_STRUCTURE_TYPE_WIN32_SURFACE_CREATE_INFO_KHR};
    float prio = 1; VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO}; VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    VkSurfaceCapabilitiesKHR caps; VkSurfaceFormatKHR formats[32]; uint32_t nf = 32; VkSwapchainCreateInfoKHR swci = {VK_STRUCTURE_TYPE_SWAPCHAIN_CREATE_INFO_KHR};
    VkSwapchainKHR swapchain; VkImage images[8]; uint32_t ni = 8; VkQueue queue; VkCommandPool pool; VkCommandBuffer cb;
    VkCommandPoolCreateInfo pci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO}; VkCommandBufferAllocateInfo cai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    VkSemaphore acquired, rendered; VkSemaphoreCreateInfo semi = {VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO};
    VkFence fence; VkFenceCreateInfo fci = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO}; PFN_vkGetDeviceProcAddr gdpa;
    (void)prev; (void)cmd; (void)show;
    if (gipa == NULL) return 2;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.lpfnWndProc = DefWindowProcW; wc.hInstance = hi; wc.lpszClassName = L"acVkClear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-vk", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, hi, NULL);
    {
        PFN_vkCreateInstance vkCreateInstance = (PFN_vkCreateInstance)gipa(NULL, "vkCreateInstance");
        app.apiVersion = VK_API_VERSION_1_1; ici.pApplicationInfo = &app; ici.enabledExtensionCount = format >= 2 ? 3 : 2; ici.ppEnabledExtensionNames = iext;
        if (vkCreateInstance(&ici, NULL, &inst) != VK_SUCCESS) return format >= 2 ? NO_FORMAT : 3;
    }
    {
        I(vkCreateWin32SurfaceKHR); I(vkEnumeratePhysicalDevices); I(vkGetPhysicalDeviceQueueFamilyProperties); I(vkGetPhysicalDeviceSurfaceSupportKHR);
        I(vkCreateDevice); I(vkGetPhysicalDeviceSurfaceCapabilitiesKHR); I(vkGetPhysicalDeviceSurfaceFormatsKHR);
        VkQueueFamilyProperties qf[16]; uint32_t nq = 16; VkBool32 ok = 0;
        sci.hinstance = hi; sci.hwnd = hwnd; vkCreateWin32SurfaceKHR(inst, &sci, NULL, &surface);
        vkEnumeratePhysicalDevices(inst, &npd, pds);
        vkGetPhysicalDeviceQueueFamilyProperties(pds[0], &nq, qf);
        for (i = 0; i < nq; i++) { vkGetPhysicalDeviceSurfaceSupportKHR(pds[0], i, surface, &ok); if (ok && (qf[i].queueFlags & VK_QUEUE_GRAPHICS_BIT)) { family = i; break; } }
        qci.queueFamilyIndex = family; qci.queueCount = 1; qci.pQueuePriorities = &prio;
        dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci; dci.enabledExtensionCount = 1; dci.ppEnabledExtensionNames = dext;
        if (vkCreateDevice(pds[0], &dci, NULL, &dev) != VK_SUCCESS) return 4;
        do {   /* a minimized window has no extent to make a swap chain of: wait until it is restored */
            while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
            vkGetPhysicalDeviceSurfaceCapabilitiesKHR(pds[0], surface, &caps);
            if (caps.currentExtent.width == 0) Sleep(50);
        } while (caps.currentExtent.width == 0);
        vkGetPhysicalDeviceSurfaceFormatsKHR(pds[0], surface, &nf, formats);
        swci.imageFormat = VK_FORMAT_UNDEFINED;
        for (i = 0; i < nf; i++) if (formats[i].format == FORMATS[format] && formats[i].colorSpace == SPACES[format]) { swci.imageFormat = formats[i].format; swci.imageColorSpace = formats[i].colorSpace; }
        if (swci.imageFormat == VK_FORMAT_UNDEFINED) return NO_FORMAT;
    }
    gdpa = (PFN_vkGetDeviceProcAddr)gipa(inst, "vkGetDeviceProcAddr");
    {
        D(vkGetDeviceQueue); D(vkCreateSwapchainKHR); D(vkGetSwapchainImagesKHR); D(vkCreateCommandPool); D(vkAllocateCommandBuffers);
        D(vkCreateSemaphore); D(vkCreateFence); D(vkAcquireNextImageKHR); D(vkWaitForFences); D(vkResetFences); D(vkResetCommandBuffer);
        D(vkBeginCommandBuffer); D(vkEndCommandBuffer); D(vkCmdPipelineBarrier); D(vkCmdClearColorImage); D(vkQueueSubmit); D(vkQueuePresentKHR);
        vkGetDeviceQueue(dev, family, 0, &queue);
        swci.surface = surface; swci.minImageCount = caps.minImageCount + 1; swci.imageExtent = caps.currentExtent; swci.imageArrayLayers = 1;
        swci.imageUsage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT; swci.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
        swci.preTransform = caps.currentTransform; swci.compositeAlpha = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR; swci.presentMode = VK_PRESENT_MODE_FIFO_KHR; swci.clipped = VK_TRUE;
        if (vkCreateSwapchainKHR(dev, &swci, NULL, &swapchain) != VK_SUCCESS) return 5;
        vkGetSwapchainImagesKHR(dev, swapchain, &ni, images);
        pci.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT; pci.queueFamilyIndex = family; vkCreateCommandPool(dev, &pci, NULL, &pool);
        cai.commandPool = pool; cai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY; cai.commandBufferCount = 1; vkAllocateCommandBuffers(dev, &cai, &cb);
        vkCreateSemaphore(dev, &semi, NULL, &acquired); vkCreateSemaphore(dev, &semi, NULL, &rendered);
        fci.flags = VK_FENCE_CREATE_SIGNALED_BIT; vkCreateFence(dev, &fci, NULL, &fence);
        end = GetTickCount() + (DWORD)(seconds * 1000);
        while (GetTickCount() < end) {
            VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO}; VkImageMemoryBarrier b = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
            VkImageSubresourceRange range = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}; VkClearColorValue colour;
            VkPipelineStageFlags stage = VK_PIPELINE_STAGE_TRANSFER_BIT; VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO}; VkPresentInfoKHR pi = {VK_STRUCTURE_TYPE_PRESENT_INFO_KHR};
            while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
            vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX); vkResetFences(dev, 1, &fence);
            if (vkAcquireNextImageKHR(dev, swapchain, UINT64_MAX, acquired, VK_NULL_HANDLE, &n) < 0) break;
            vkResetCommandBuffer(cb, 0); vkBeginCommandBuffer(cb, &bi);
            b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED; b.image = images[n]; b.subresourceRange = range;
            b.oldLayout = VK_IMAGE_LAYOUT_UNDEFINED; b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL; b.dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
            vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, NULL, 0, NULL, 1, &b);
            target_colour(frame, ENCODINGS[format], colour.float32);
            vkCmdClearColorImage(cb, images[n], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &colour, 1, &range);
            b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL; b.newLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR; b.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT; b.dstAccessMask = 0;
            vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, 0, 0, NULL, 0, NULL, 1, &b);
            vkEndCommandBuffer(cb);
            si.waitSemaphoreCount = 1; si.pWaitSemaphores = &acquired; si.pWaitDstStageMask = &stage; si.commandBufferCount = 1; si.pCommandBuffers = &cb;
            si.signalSemaphoreCount = 1; si.pSignalSemaphores = &rendered; vkQueueSubmit(queue, 1, &si, fence);
            pi.waitSemaphoreCount = 1; pi.pWaitSemaphores = &rendered; pi.swapchainCount = 1; pi.pSwapchains = &swapchain; pi.pImageIndices = &n;
            vkQueuePresentKHR(queue, &pi);
            frame++; Sleep(50);
        }
    }
    return 0;
}
