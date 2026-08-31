<script lang="ts">
  /** 思考面板：折叠行。流式中实时追加（展开 + 计时 + 吸底），结束
   *  自动折叠为「已思考 · 用时 Ns」，可展开回看。active = 正在思考。 */
  import { Brain, ChevronRight, Loader2 } from "@lucide/svelte";

  let {
    active,
    text,
    startedAt,
    endedAt,
  }: {
    active: boolean;
    text: string;
    startedAt?: number;
    endedAt?: number;
  } = $props();

  let open = $state(false);
  // 活动态强制展开；结束时自动折叠。手动收起不被覆盖——
  // 本 effect 只在 active 变化时执行，不追踪 text。
  $effect(() => {
    open = active;
  });

  // 活动态的跳动计时
  let now = $state(Date.now());
  $effect(() => {
    if (!active) return;
    const timer = setInterval(() => (now = Date.now()), 500);
    return () => clearInterval(timer);
  });

  const elapsed = $derived(((endedAt ?? now) - (startedAt ?? 0)) / 1000);

  let bodyEl = $state<HTMLDivElement>();
  // 思考正文随增长吸底（只在展开且活动时）
  $effect(() => {
    void text;
    if (bodyEl && active) bodyEl.scrollTop = bodyEl.scrollHeight;
  });
</script>

<div>
  <button
    type="button"
    class="-mx-2 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-accent/60"
    onclick={() => (open = !open)}
  >
    {#if active}
      <Loader2 class="size-3.5 shrink-0 animate-spin text-primary" />
      <span class="text-[13px] text-muted-foreground"
        >思考中… {elapsed.toFixed(1)}s</span
      >
    {:else}
      <Brain class="size-3.5 shrink-0 text-muted-foreground" />
      <span class="text-[13px] text-muted-foreground"
        >已思考 · 用时 {elapsed.toFixed(1)}s</span
      >
    {/if}
    <span class="min-w-0 flex-1"></span>
    <ChevronRight
      class={`size-3.5 shrink-0 text-muted-foreground/60 transition-transform ${open ? "rotate-90" : ""}`}
    />
  </button>
  {#if open}
    <div
      bind:this={bodyEl}
      class="mt-1 ml-6 max-h-52 overflow-y-auto pr-2 text-[13px] leading-relaxed whitespace-pre-wrap text-muted-foreground"
    >
      {text}
    </div>
  {/if}
</div>
