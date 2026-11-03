---
name: issues-driven
description: trig when user say "开个issues讨论一下"
---

###  issue-driven

产品开发过程中，使用`issue-driven`范式。用户提出提出原始issue ，agent按照如下layout 整理本地issue workspace，分析对齐用户需求，商定adr，route.期间如若存在模糊边界或工程限制，应与用户沟通对齐确认方向。

- 应由用户主导引导进入此工作流，仅当用户明确提出issue时采用这种开发文档组织形式；几个轮次内完成的普通工作，直接拟定方案对齐用户然后实施即可。

- issue.md : 记录原始需求和agent分析后的目标spec ticket。，使用adr / route 辅助解释实际技术决策和实施路线。
- progress.md :  可选文档，复杂需求需要多轮记录实施轨迹和阶段性交付检查，对齐用户真实期望时使用。

```
.issues/
|-open/
||-x-<feat|fix|...>-issue/        issue.md , adr.md , route.md , [progress.md]
|-closed
||- arhcvied issues ,write close.md to explain how the issue Meet the completion criteria.
```

### 
