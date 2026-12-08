use eframe::egui;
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
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("PromptGraph · 会话思维树与图谱")
            .with_inner_size([1440.0, 900.0])
            .with_min_inner_size([960.0, 620.0]),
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
