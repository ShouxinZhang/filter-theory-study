  document.addEventListener("DOMContentLoaded", () => {
    docRoot = document.getElementById("doc-root");
    if (!docRoot) return;
    buildWorkbenchDOM();
    attachSplitToolbarButton();
    setupRightPaneSyncEvents();

    // 与双栏/锚点恢复并行拉取 __raw，避免阻塞首屏落位
    rawInitPromise = fetchRawChildren()
      .then((list) => {
        rawChildren = list;
        liveReady = rawChildren.length === docRoot.children.length;
      })
      .catch(() => {});

    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    setupReadingAnchorTracking();
    if (isSplit) setSplitMode(true, { initial: true });
    else if (!location.hash) restoreReadingAnchor(loadSavedAnchor());

    window.addEventListener("storage", (e) => {
      if (!e.key || e.key === store.key("editor.autoSave")) {
        autoSave = store.get("editor.autoSave") !== "0";
        syncMenuChecks();
      }
      if (!e.key || e.key === store.key("editor.linkSync")) {
        linkSync = store.get("editor.linkSync") !== "0";
        syncMenuChecks();
        if (isSplit) updatePeerIndicator(false);
      }
    });

    liveLoop();
  });
})();
