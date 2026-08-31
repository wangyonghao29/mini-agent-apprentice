<script lang="ts">
  /** 时间线：items + thinking/streaming 的滚动渲染区。用户在底部附近时自动吸底，
   *  上滚回看时不改变滚动位置（贴底判断阈值 80px）。
   *  waiting = 任务运行中但本步尚无产出（无思考、无文本、工具未运行），
   *  显示「思考中…」占位。 */
  import { CircleAlert, Loader2 } from "@lucide/svelte";
  import MessageBubble from "./MessageBubble.svelte";
  import StepDivider from "./StepDivider.svelte";
  import ThinkingBlock from "./ThinkingBlock.svelte";
  import ToolCard from "./ToolCard.svelte";
  import type { TimelineItem } from "@/timeline/model";

  let {
    items,
    thinking,
    thinkingStartedAt,
    streaming,
    busy,
    onDecide,
  }: {
    items: TimelineItem[];
    thinking: string;
    thinkingStartedAt: number | null;
    streaming: string;
    busy: boolean;
    /** 审批决议上抛给 store（POST decision），逐层透传到 ToolCard */
    onDecide: (approvalId: string, approved: boolean) => void;
  } = $props();

  let scrollEl = $state<HTMLDivElement>();
  let contentEl = $state<HTMLDivElement>();

  // 贴底跟随：内容高度一变（流式增量、新消息、审批卡折叠/展开）就在用户仍处于
  // 底部附近时跟上。用 ResizeObserver 而非框架依赖——高度变化必然触发。
  // 「贴底」以变化前的高度判定（气泡换正文会一次性长高一大截，变化后再判就迟了）。
  $effect(() => {
    const el = scrollEl;
    const content = contentEl;
    if (!el || !content) return;
    let lastHeight = content.getBoundingClientRect().height;
    const ro = new ResizeObserver(() => {
      const heightBefore = lastHeight;
      lastHeight = content.getBoundingClientRect().height;
      const distBefore = heightBefore - el.scrollTop - el.clientHeight;
      if (distBefore < 80) el.scrollTop = el.scrollHeight;
    });
    ro.observe(content);
    return () => ro.disconnect();
  });

  const last = $derived(items[items.length - 1]);
  const waiting = $derived(
    busy &&
      thinking === "" &&
      streaming === "" &&
      (last === undefined || last.kind === "user" || last.kind === "step"),
  );
</script>

<div
  bind:this={scrollEl}
  class="min-h-0 flex-1 overflow-y-auto [overflow-anchor:none]"
>
  <div
    bind:this={contentEl}
    class="mx-auto flex max-w-3xl flex-col gap-5 px-8 py-8"
  >
    {#each items as item, i (i)}
      {#if item.kind === "user" || item.kind === "assistant"}
        <MessageBubble role={item.kind} text={item.text} />
      {:else if item.kind === "tool"}
        <ToolCard tool={item} {onDecide} />
      {:else if item.kind === "thinking"}
        <ThinkingBlock
          active={false}
          text={item.text}
          startedAt={item.startedAt}
          endedAt={item.endedAt}
        />
      {:else if item.kind === "step"}
        <StepDivider step={item.step} />
      {:else if item.kind === "system-note"}
        <p class="mx-auto w-fit text-xs text-muted-foreground/80">
          {item.text}
        </p>
      {:else if item.kind === "error"}
        <p
          class="mx-auto flex w-fit items-center gap-1.5 rounded-full bg-destructive/10 px-3.5 py-1.5 text-xs text-destructive"
        >
          <CircleAlert class="size-3.5" />
          {item.message}
        </p>
      {:else if item.kind === "interrupted"}
        <p class="mx-auto w-fit text-xs text-muted-foreground/80">已中断</p>
      {/if}
    {/each}
    {#if thinking}
      <ThinkingBlock
        active
        text={thinking}
        startedAt={thinkingStartedAt ?? undefined}
      />
    {/if}
    {#if streaming}
      <MessageBubble role="assistant" text={streaming} streaming />
    {/if}
    {#if waiting}
      <p class="flex items-center gap-2 px-2 text-[13px] text-muted-foreground">
        <Loader2 class="size-3.5 animate-spin text-primary" /> 思考中…
      </p>
    {/if}
  </div>
</div>
