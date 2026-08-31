<script lang="ts">
  /** 消息气泡：user 为纯文本块；assistant 为 markdown 渲染
   *  （marked + DOMPurify 消毒后 {@html}），代码块走 highlight.js 着色；
   *  流式期间只做基础排版，结束后再高亮代码块。流式时尾部显示光标。 */
  import DOMPurify from "dompurify";
  import hljs from "highlight.js/lib/common";
  import { Marked } from "marked";

  let {
    role,
    text,
    streaming = false,
  }: {
    role: "user" | "assistant";
    text: string;
    streaming?: boolean;
  } = $props();

  /** 指定语言优先，否则自动检测 */
  const markdownHighlighted = new Marked({
    gfm: true,
    breaks: true,
    renderer: {
      code({ text, lang }: { text: string; lang?: string }): string {
        const language = (lang ?? "").trim().split(/\s+/)[0] ?? "";
        const body =
          language && hljs.getLanguage(language)
            ? hljs.highlight(text, { language }).value
            : hljs.highlightAuto(text).value;
        const cls = language ? `hljs language-${language}` : "hljs";
        return `<pre><code class="${cls}">${body}</code></pre>`;
      },
    },
  });
  const markdownPlain = new Marked({ gfm: true, breaks: true });

  const html = $derived(
    role === "assistant"
      ? DOMPurify.sanitize(
          (streaming ? markdownPlain : markdownHighlighted).parse(text, {
            async: false,
          }),
        )
      : "",
  );
</script>

{#if role === "user"}
  <div class="flex justify-start">
    <div
      class="max-w-[85%] rounded-2xl bg-bubble px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap text-foreground"
    >
      {text}
    </div>
  </div>
{:else}
  <div class="prose-chat min-w-0">
    <!-- eslint-disable-next-line svelte/no-at-html-tags -- DOMPurify 消毒后才注入 -->
    {@html html}
    {#if streaming}<span
        class="ml-0.5 inline-block h-4 w-[3px] translate-y-0.5 animate-pulse rounded-full bg-primary"
      ></span>{/if}
  </div>
{/if}
