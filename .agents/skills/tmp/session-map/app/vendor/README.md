# PromptGraph native resize patches

Cargo uses local copies of winit 0.30.13 (upstream commit `e9809ef5`) and eframe 0.29.1 (`fe368bac`). Their license files accompany each crate.

The winit changes are in the X11 platform API, Linux window attributes, X11 atoms, event processor, window implementation and the x11rb feature list. An opted-in window pairs each EWMH sync request with its configure event and acknowledges the matching presented size. If counter setup fails, the window advertises the standard close and ping protocols.

The eframe change is in `src/native/glow_integration.rs`. On Linux it opts the Glow root window into the X11 handshake, then signals the matching size after a successful buffer swap. When upgrading either crate, recheck both ends of the handshake with the native window edge under sustained drag.
