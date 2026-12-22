# AutoControl documentation

New here? Read the [README](../README.md) first ([繁體中文](../README/README_zh-TW.md) ·
[简体中文](../README/README_zh-CN.md)).

## Guides

| | English | 繁體中文 | 简体中文 |
|---|---|---|---|
| Installation and configuration | [Read](guides/en/setup.md) | [閱讀](guides/zh-TW/setup.md) | [阅读](guides/zh-CN/setup.md) |
| Using AutoControl | [Read](guides/en/usage.md) | [閱讀](guides/zh-TW/usage.md) | [阅读](guides/zh-CN/usage.md) |
| Agents and integrations | [Read](guides/en/integrations.md) | [閱讀](guides/zh-TW/integrations.md) | [阅读](guides/zh-CN/integrations.md) |
| Development | [Read](guides/en/development.md) | [閱讀](guides/zh-TW/development.md) | [阅读](guides/zh-CN/development.md) |

[The manual](https://autocontrol.readthedocs.io/en/latest/) describes every feature in detail, in English and Chinese.
Its source is in [`docs/source`](source/index.rst). The [examples](../examples/README.md) are scripts to run and
change.

## Agent tasks

For tasks that survive a restart, wait for a person or run on several computers.

- [Managed agent tasks](AGENT_TASKS.md): tasks, workflows, skills, triggers and recovery
- Proving that a stopped task was completed: [English](guides/en/evidence.md) ·
  [繁體中文](guides/zh-TW/evidence.md) · [简体中文](guides/zh-CN/evidence.md)
- [AutoControl for AI agents](../AI.md): advice for the agent itself

## Reference

- [Capability matrix](CAPABILITY_MATRIX.md): how stable each part is and where it is tested
- [API lifecycle](API_LIFECYCLE.md): what may change between versions
- [Changelog](../CHANGELOG.md) and [update log](updates/README.md): what changed, and why

## For contributors

- [Contributing](../CONTRIBUTING.md), [architecture](../architecture.md), [module map](../architecture_explore.md) and
  [open work](../Progress.md)
- Contracts: [process memory and observation](process_memory_contract.md),
  [releasing media](media_retirement_contract.md), [Windows automation](windows_automation_architecture.md)
- Earlier implementation notes: [English](guides/en/implementation-notes.md) ·
  [繁體中文](guides/zh-TW/implementation-notes.md) · [简体中文](guides/zh-CN/implementation-notes.md)
- Parts with a README of their own: [browser extension](../browser-extension/README.md),
  [language server](../autocontrol-lsp/README.md), [self-healing benchmark](../benchmarks/self_healing/README.md),
  [Android helper](../native/android_helper/README.md), [Linux owner service](../native/owner_service/README.md),
  [Windows observation fixtures](../test/fixtures/native_memory/README.md)
