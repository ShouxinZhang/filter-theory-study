use eframe::egui;
use prompt_graph::store::{find_workspace_root, UiStateStore};
use prompt_graph::ui::i18n::strings;
use prompt_graph::ui::PromptGraphApp;

fn parse_initial_session() -> Option<String> {
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--session" || arg == "-s" {
            return args.next().filter(|s| !s.trim().is_empty());
        }
        if let Some(rest) = arg.strip_prefix("--session=") {
            if !rest.trim().is_empty() {
                return Some(rest.to_string());
            }
        }
        if !arg.starts_with('-') && !arg.trim().is_empty() {
            return Some(arg);
        }
    }
    None
}

fn main() -> eframe::Result<()> {
    let initial_session = parse_initial_session();
    let workspace_root = find_workspace_root();
    let ui_state = UiStateStore::load(workspace_root.as_deref());

    let win_w = if ui_state.window_size[0].is_finite() {
        ui_state.window_size[0].clamp(960.0, 3840.0)
    } else {
        1440.0
    };
    let win_h = if ui_state.window_size[1].is_finite() {
        ui_state.window_size[1].clamp(620.0, 2160.0)
    } else {
        900.0
    };

    let mut viewport = egui::ViewportBuilder::default()
        .with_title(strings(ui_state.locale).app_window_title)
        .with_decorations(false)
        .with_inner_size([win_w, win_h])
        .with_min_inner_size([960.0, 620.0]);

    if let Some([x, y]) = ui_state.window_pos {
        if x.is_finite() && y.is_finite() {
            viewport = viewport.with_position([x, y]);
        }
    }
    if ui_state.maximized {
        viewport = viewport.with_maximized(true);
    }

    let options = eframe::NativeOptions {
        viewport,
        ..Default::default()
    };

    eframe::run_native(
        "PromptGraph",
        options,
        Box::new(move |cc| {
            Ok(Box::new(PromptGraphApp::new_with_session(
                cc,
                initial_session.as_deref(),
            )))
        }),
    )
}
