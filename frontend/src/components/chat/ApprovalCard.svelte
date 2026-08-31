<script lang="ts">
  /** 审批卡：写入类工具的 diff 预览 + 批准/拒绝操作，决议由父级组件上抛。 */
  import { Check, ShieldAlert, X } from "@lucide/svelte";
  import type { DiffLine } from "@/api/types";
  import { Button } from "@/components/ui/button";
  import DiffView from "./DiffView.svelte";

  let {
    tool,
    diff,
    decision,
    timedOut,
    onDecide,
  }: {
    tool: string;
    diff: DiffLine[];
    decision: "pending" | "approved" | "rejected";
    timedOut: boolean;
    onDecide: (approved: boolean) => void;
  } = $props();
</script>

{#if decision === "pending"}
  <div class="mt-2 ml-6 space-y-3 rounded-xl border bg-card p-3 shadow-sm">
    <div
      class="flex items-center gap-1.5 text-[13px] font-medium text-amber-600 dark:text-amber-400"
    >
      <ShieldAlert class="size-3.5" />
      {tool} 是写入操作，需要你的批准
    </div>
    {#if diff.length > 0}
      <DiffView lines={diff} />
    {/if}
    <div class="flex justify-end gap-2">
      <Button
        variant="ghost"
        size="sm"
        class="text-muted-foreground"
        onclick={() => onDecide(false)}
      >
        拒绝
      </Button>
      <Button size="sm" onclick={() => onDecide(true)}>批准</Button>
    </div>
  </div>
{:else if decision === "approved"}
  <p
    class="mt-1 ml-6 flex items-center gap-1.5 py-0.5 text-xs text-muted-foreground"
  >
    <Check class="size-3 text-success" /> 已批准
  </p>
{:else}
  <p
    class="mt-1 ml-6 flex items-center gap-1.5 py-0.5 text-xs text-muted-foreground"
  >
    <X class="size-3 text-destructive" />
    已拒绝{timedOut ? "（审批超时，按拒绝处理）" : ""}
  </p>
{/if}
