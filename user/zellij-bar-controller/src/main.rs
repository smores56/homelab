use std::collections::BTreeMap;
use zellij_tile::prelude::*;

const BAR: &str = "compact-bar";

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
struct View {
    mode: InputMode,
    base_mode: Option<InputMode>,
}

impl View {
    fn wants_bar(self) -> bool {
        self.mode != self.base_mode.unwrap_or(InputMode::Normal)
    }
}

#[derive(Default)]
struct BarController {
    views: BTreeMap<ClientId, View>,
    tabs: usize,
    permitted: bool,
}

register_shared_plugin!(BarController);

impl ZellijSharedPlugin for BarController {
    fn load(&mut self, _configuration: BTreeMap<String, String>) {
        subscribe(&[
            EventType::ModeUpdate,
            EventType::TabUpdate,
            EventType::PermissionRequestResult,
        ]);
        // Zellij 0.46.1 never shows this dialog for a plugin with no pane
        // (upstream #4982), so the installer pre-grants these two. Without the
        // grant the controller stays inert and the bar stays visible.
        request_permission(&[
            PermissionType::ReadApplicationState,
            PermissionType::ChangeApplicationState,
        ]);
    }

    fn client_connected(&mut self, client_id: ClientId) {
        self.views.entry(client_id).or_default();
        self.reconcile();
    }

    fn client_disconnected(&mut self, client_id: ClientId) {
        self.views.remove(&client_id);
        self.reconcile();
    }

    fn update(&mut self, event: Event, context: EventContext) -> RenderResponse {
        match event {
            Event::ModeUpdate(mode_info) => {
                if let Some(client_id) = context.client_id {
                    self.views.insert(
                        client_id,
                        View {
                            mode: mode_info.mode,
                            base_mode: mode_info.base_mode,
                        },
                    );
                }
            }
            Event::TabUpdate(tabs) => self.tabs = tabs.len(),
            Event::PermissionRequestResult(status) => {
                self.permitted = status == PermissionStatus::Granted;
            }
            _ => return RenderResponse::Nothing,
        }
        self.reconcile();
        RenderResponse::Nothing
    }
}

impl BarController {
    fn wants_bar(&self) -> bool {
        self.tabs > 1 || self.views.values().any(|view| view.wants_bar())
    }

    fn reconcile(&mut self) {
        if !self.permitted {
            return;
        }
        // Commands are ordered by the server, so reissuing the current wish is
        // cheaper than caching a state that a stale ModeUpdate can overwrite.
        if self.wants_bar() {
            show_bars();
        } else {
            hide_bars(vec![BAR.to_owned()]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn view(mode: InputMode, base_mode: Option<InputMode>) -> View {
        View { mode, base_mode }
    }

    fn controller(mode: InputMode, tabs: usize) -> BarController {
        let mut controller = BarController {
            tabs,
            permitted: true,
            ..BarController::default()
        };
        controller.views.insert(1, view(mode, None));
        controller
    }

    #[test]
    fn the_bar_is_wanted_in_an_active_mode_or_with_a_second_tab() {
        assert!(!view(InputMode::Normal, None).wants_bar());
        assert!(view(InputMode::Pane, None).wants_bar());
        assert!(controller(InputMode::Normal, 2).wants_bar());
    }

    #[test]
    fn the_base_mode_counts_as_normal() {
        let locked = Some(InputMode::Locked);
        assert!(!view(InputMode::Locked, locked).wants_bar());
        assert!(view(InputMode::Pane, locked).wants_bar());
    }

    #[test]
    fn any_client_in_an_active_mode_keeps_the_bar_wanted() {
        let mut controller = controller(InputMode::Normal, 1);
        controller.views.insert(2, view(InputMode::Pane, None));
        assert!(controller.wants_bar());
        controller.views.remove(&2);
        assert!(!controller.wants_bar());
    }

    #[test]
    fn a_new_client_does_not_hide_another_clients_bar() {
        let mut controller = controller(InputMode::Pane, 1);
        controller.views.insert(2, View::default());
        assert!(controller.wants_bar());
    }
}
