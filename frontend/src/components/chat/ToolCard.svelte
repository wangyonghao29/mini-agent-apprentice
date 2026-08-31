<script lang="ts">
  /** 工具行：无框折叠行 —— 图标 + 工具名 + 路径 + 状态 + 展开箭头；展开后缩进
   *  看参数与结果（浅色 mono 块）。写入类工具的审批子状态内嵌 ApprovalCard
   *  （等待中保持展开，已决议折叠成一行）。 */
  import {
    BookOpen,
    Calculator,
    Check,
    ChevronRight,
    Clock,
    FilePlus2,
    FileText,
    Folder,
    Loader2,
    Pencil,
    Wrench,
    X,
  } from "@lucide/svelte";
  import type { TimelineItem } from "@/timeline/model";
  import ApprovalCard from "./ApprovalCard.svelte";

  let {
    tool,
    onDecide,
  }: {
    tool: Extract<TimelineItem, { kind: "tool" }>;
    /** 审批决议上抛（store 发 POST decision）；无审批态时不渲染审批卡 */
    onDecide: (approvalId: string, approved: boolean) => void;
  } = $props();

  // 审批等待中强制展开并滚入视野（用户要看着 diff 决策；展开改变高度，
  // Timeline 的吸底 effect 不追踪这种变化），其余按需折叠
  let rootEl = $state<HTMLDivElement>();
  const pending = $derived(tool.approval?.decision === "pending");
  $effect(() => {
    if (pending) {
      open = true;
      queueMicrotask(() =>
        rootEl?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
      );
    }
  });

  let open = $state(false);

  // 未映射的工具统一回退 Wrench
  const TOOL_ICON: Record<string, typeof Wrench> = {
    get_current_time: Clock,
    calculator: Calculator,
    list_dir: Folder,
    read_file: FileText,
    read_skill: BookOpen,
    write_file: FilePlus2,
    edit_file: Pencil,
  };

  /** 工具结果/参数的 JSON 美化：后端约定结果是 JSON 字符串 */
  function prettyJson(value: unknown): string {
    if (typeof value !== "string") return JSON.stringify(value, null, 2) ?? "";
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }

  const Icon = $derived(TOOL_ICON[tool.name] ?? Wrench);
  const pathLabel = $derived(
    typeof tool.arguments.path === "string" ? tool.arguments.path : "",
  );
</script>

<div bind:this={rootEl}>
  <button
    type="button"
    class="-mx-2 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-accent/60"
    aria-expanded={open}
    onclick={() => (open = !open)}
  >
    <Icon class="size-3.5 shrink-0 text-muted-foreground" />
    <span class="font-mono text-[13px]">{tool.name}</span>
    {#if pathLabel}
      <span
        class="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground"
      >
        {pathLabel}
      </span>
    {:else}
      <span class="flex-1"></span>
    {/if}
    {#if tool.status === "running"}
      <Loader2
        class="size-3.5 shrink-0 animate-spin text-primary"
        aria-label="执行中"
      />
    {:else if tool.status === "done"}
      <Check class="size-3.5 shrink-0 text-success" aria-label="成功" />
    {:else}
      <X class="size-3.5 shrink-0 text-destructive" aria-label="失败" />
    {/if}
    <ChevronRight
      class={`size-3.5 shrink-0 text-muted-foreground/60 transition-transform ${open ? "rotate-90" : ""}`}
    />
  </button>

  {#if open}
    <div class="mt-1 ml-6 space-y-2">
      <details>
        <summary
          class="cursor-pointer text-xs text-muted-foreground select-none"
          >参数</summary
        >
        <div
          class="mt-1 overflow-x-auto rounded-lg bg-muted/70 p-2.5 font-mono text-xs leading-relaxed whitespace-pre"
        >
          {prettyJson(tool.arguments)}
        </div>
      </details>
      {#if tool.result !== undefined}
        <details>
          <summary
            class="cursor-pointer text-xs text-muted-foreground select-none"
            >结果</summary
          >
          <div
            class="mt-1 max-h-72 overflow-auto rounded-lg bg-muted/70 p-2.5 font-mono text-xs leading-relaxed whitespace-pre
              {tool.status === 'failed' ? 'text-destructive' : ''}"
          >
            {prettyJson(tool.result)}
          </div>
        </details>
      {/if}
    </div>
  {/if}

  {#if tool.approval}
    {@const approval = tool.approval}
    <ApprovalCard
      tool={tool.name}
      diff={approval.diff}
      decision={approval.decision}
      timedOut={approval.timedOut}
      onDecide={(approved) => onDecide(approval.id, approved)}
    />
  {/if}
</div>
