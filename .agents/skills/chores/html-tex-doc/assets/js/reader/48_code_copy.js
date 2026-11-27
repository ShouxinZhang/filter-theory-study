  // ---------- 围栏代码块一键复制（事件委托，兼容双栏实时热修补） ----------
  document.addEventListener("click", (e) => {
    const btn = e.target.closest?.(".code-copy");
    if (!btn) return;
    const code = btn.closest(".code-block")?.querySelector("pre > code");
    if (!code) return;
    const text = code.textContent || "";
    const done = () => {
      const prev = btn.textContent;
      btn.textContent = "已复制";
      btn.classList.add("copied");
      clearTimeout(btn._htdT);
      btn._htdT = setTimeout(() => { btn.textContent = prev || "复制"; btn.classList.remove("copied"); }, 1400);
    };
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).then(done, () => {
        const ta = document.createElement("textarea");
        ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); } catch {}
        ta.remove(); done();
      });
    } else {
      const ta = document.createElement("textarea");
      ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); } catch {}
      ta.remove(); done();
    }
  });
