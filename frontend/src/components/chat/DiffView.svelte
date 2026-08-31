<script lang="ts">
  /** diff 预览：恒深色块（与代码块同底，深浅主题一致），add 绿 / del 红 / ctx 弱化。 */
  import type { DiffLine } from "@/api/types";

  let { lines }: { lines: DiffLine[] } = $props();

  const LINE_VIEW: Record<
    DiffLine["type"],
    { className: string; marker: string }
  > = {
    ctx: { className: "text-code-foreground/55", marker: " " },
    add: { className: "bg-emerald-400/10 text-emerald-300", marker: "+" },
    del: { className: "bg-red-400/10 text-red-300", marker: "−" },
  };
</script>

<div
  class="overflow-x-auto rounded-lg bg-code-bg py-1.5 font-mono text-[12.5px] leading-relaxed text-code-foreground"
>
  {#each lines as line, i (i)}
    <div class="px-3 whitespace-pre {LINE_VIEW[line.type].className}">
      <span class="pr-1.5 opacity-60 select-none"
        >{LINE_VIEW[line.type].marker}</span
      >{line.text}
    </div>
  {/each}
</div>
