<script lang="ts">
  /** 输入区：内嵌无边框 textarea + 发送/停止按钮 + 斜杠命令菜单。
   *  回车发送、Shift+回车换行；输入法组词中的回车不发送（isComposing）。
   *  命令是发送前的文本替换：/name 参数 → 模板展开 $ARGUMENTS 后作为
   *  普通消息发送。 */
  import { ArrowUp, CornerDownLeft, Square } from "@lucide/svelte";
  import { getExtensions, type Extensions } from "@/api/endpoints";
  import { Button } from "@/components/ui/button";
  import { Textarea } from "@/components/ui/textarea";
  import { backendStore } from "@/stores/backend.svelte";

  let {
    busy,
    onSend,
    onStop,
  }: {
    busy: boolean;
    onSend: (text: string) => void;
    onStop: () => void;
  } = $props();

  let draft = $state("");
  let extensions = $state<Extensions>({ commands: [], skills: [] });
  let menuIndex = $state(0);

  $effect(() => {
    const baseUrl = backendStore.baseUrl;
    if (!baseUrl) return;
    // 失败静默:命令列表拿不到只是 / 菜单为空,不值得打断用户
    void getExtensions(baseUrl).then(
      (data) => (extensions = data),
      () => {},
    );
  });

  // 草稿以 / 开头即进入命令模式：按已敲的前缀过滤菜单
  const commandPrefix = $derived(
    draft.startsWith("/") ? (draft.slice(1).split(/\s/)[0] ?? "") : null,
  );
  const menuCommands = $derived(
    commandPrefix === null
      ? []
      : extensions.commands.filter((c) => c.name.startsWith(commandPrefix)),
  );
  const menuOpen = $derived(
    commandPrefix !== null && menuCommands.length > 0 && menuIndex >= 0,
  );

  $effect(() => {
    // 前缀变了菜单重新过滤，选中项回到第一条
    void commandPrefix;
    menuIndex = 0;
  });

  function pick(name: string): void {
    draft = `/${name} `;
  }

  /** 匹配到命令 → 模板展开（$ARGUMENTS 代入命令后的剩余文本）；未匹配原样发送 */
  function expandCommand(text: string): string {
    const match = /^\/(\S+)\s*([\s\S]*)$/.exec(text);
    if (!match) return text;
    const [, name, args] = match;
    const command = extensions.commands.find((c) => c.name === name);
    return command
      ? command.template.replaceAll("$ARGUMENTS", args.trim())
      : text;
  }

  function submit(): void {
    const text = draft.trim();
    if (!text || busy) return;
    draft = "";
    menuIndex = -1;
    onSend(expandCommand(text));
  }

  /** 菜单描述：命令 frontmatter 的 description，退回模板首条非空行 */
  function describe(command: {
    description: string;
    template: string;
  }): string {
    return (
      command.description ||
      (command.template
        .split("\n")
        .find((line) => line.trim())
        ?.slice(0, 60) ??
        "")
    );
  }
</script>

<footer class="shrink-0 px-6 pb-4">
  <div class="relative mx-auto max-w-3xl">
    {#if menuOpen}
      <div
        class="absolute bottom-full left-0 z-10 mb-2 max-h-64 w-full overflow-y-auto rounded-xl border bg-popover p-1 shadow-lg"
      >
        {#each menuCommands as command, i (command.name)}
          <button
            type="button"
            class="flex w-full flex-col items-start gap-0.5 rounded-lg px-3 py-2 text-left
              {i === menuIndex ? 'bg-accent' : 'hover:bg-accent/50'}"
            onclick={() => pick(command.name)}
            onmouseenter={() => (menuIndex = i)}
          >
            <span class="font-mono text-[13px]">/{command.name}</span>
            <span class="line-clamp-1 text-xs text-muted-foreground">
              {describe(command)}
            </span>
          </button>
        {/each}
        <p
          class="flex items-center gap-1.5 px-3 pt-1.5 pb-1 text-[11px] text-muted-foreground/70"
        >
          <CornerDownLeft class="size-3" /> Tab 补全 · ↑↓ 切换 · 继续输入即过滤
        </p>
      </div>
    {/if}
    <div
      class="rounded-2xl border bg-card shadow-sm transition-colors focus-within:border-ring/40"
    >
      <Textarea
        bind:value={draft}
        placeholder="输入指令，/ 唤起命令"
        rows={1}
        class="field-sizing-content max-h-48 min-h-14 resize-none border-0 bg-transparent
          px-4 pt-3.5 pb-1 text-[15px] shadow-none focus-visible:ring-0 dark:bg-transparent"
        onkeydown={(e) => {
          if (e.isComposing) return;
          if (menuOpen && e.key === "ArrowDown") {
            e.preventDefault();
            menuIndex = (menuIndex + 1) % menuCommands.length;
          } else if (menuOpen && e.key === "ArrowUp") {
            e.preventDefault();
            menuIndex =
              (menuIndex - 1 + menuCommands.length) % menuCommands.length;
          } else if (menuOpen && e.key === "Tab") {
            e.preventDefault();
            pick(menuCommands[menuIndex].name);
          } else if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
        }}
      />
      <div class="flex items-center justify-between px-3.5 pb-2.5">
        <p class="text-[11px] text-muted-foreground/70">
          回车发送 · Shift+回车换行
        </p>
        {#if busy}
          <Button
            variant="outline"
            size="icon-sm"
            class="rounded-full"
            aria-label="停止"
            onclick={onStop}
          >
            <Square class="size-3 fill-current" />
          </Button>
        {:else}
          <Button
            size="icon-sm"
            class="rounded-full"
            disabled={!draft.trim()}
            aria-label="发送"
            onclick={submit}
          >
            <ArrowUp class="size-4" />
          </Button>
        {/if}
      </div>
    </div>
  </div>
</footer>
