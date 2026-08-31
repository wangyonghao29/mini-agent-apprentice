<script lang="ts">
  /** 轮次分隔线：标注 agent 循环的轮次（调一次模型 = 一步）。 */
  let { step }: { step: number } = $props();
</script>

<div class="flex items-center gap-3 py-1.5" aria-label="第 {step} 步">
  <span class="h-px flex-1 bg-border/70"></span>
  <span class="text-[11px] tracking-wider text-muted-foreground/70"
    >第 {step} 步</span
  >
  <span class="h-px flex-1 bg-border/70"></span>
</div>
