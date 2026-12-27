#include <nlohmann/json.hpp>

#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <optional>
#include <string>
#include <string_view>

#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

namespace {
  using json = nlohmann::json;

  std::string socketPath() {
    if (const char* path = std::getenv("UMBRIEL_SOCKET"); path != nullptr && *path != '\0') {
      return path;
    }
    const char* runtime = std::getenv("XDG_RUNTIME_DIR");
    const char* display = std::getenv("WAYLAND_DISPLAY");
    return runtime != nullptr && display != nullptr
        ? std::string(runtime) + "/umbriel-" + display + ".sock"
        : std::string{};
  }

  // Returns the reply line, or an empty string on I/O failure.
  std::string exchange(int fd, const json& request) {
    const std::string payload = request.dump() + "\n";
    if (send(fd, payload.data(), payload.size(), MSG_NOSIGNAL) != static_cast<ssize_t>(payload.size())) {
      return {};
    }
    std::string line;
    std::array<char, 4096> chunk{};
    while (line.find('\n') == std::string::npos) {
      const ssize_t received = recv(fd, chunk.data(), chunk.size(), 0);
      if (received <= 0 || line.size() + static_cast<size_t>(received) > (1U << 20)) {
        return {};
      }
      line.append(chunk.data(), static_cast<size_t>(received));
    }
    return line;
  }

  std::optional<int> connectTo(const std::string& path) {
    if (path.empty() || path.size() >= sizeof(sockaddr_un::sun_path)) {
      return std::nullopt;
    }
    const int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) {
      return std::nullopt;
    }
    sockaddr_un addr{};
    addr.sun_family = AF_UNIX;
    std::memcpy(addr.sun_path, path.data(), path.size());
    if (connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0) {
      close(fd);
      return std::nullopt;
    }
    return fd;
  }

  // Umbriel answers one request per connection and then closes it. The query
  // and the action therefore need their own sockets: reusing the first would
  // write the action into a peer that is already gone.
  std::optional<std::string> request(const std::string& path, const json& payload) {
    const auto fd = connectTo(path);
    if (!fd) {
      return std::nullopt;
    }
    std::string reply = exchange(*fd, payload);
    close(*fd);
    if (reply.empty()) {
      return std::nullopt;
    }
    return reply;
  }

  int run(std::string_view direction) {
    const bool left = direction == "left";
    const std::string path = socketPath();

    const auto reply = request(path, {{"cmd", "windows"}});
    if (!reply) {
      return 1;
    }
    const json windows = json::parse(*reply, nullptr, false);
    if (windows.is_discarded() || !windows.contains("ok") || !windows["ok"].is_array()) {
      return 1;
    }
    // `active` is the seat focus; `focused` is the workspace's remembered
    // focus when no window holds the seat. The native actions use the same
    // order, so a miss here must fall through rather than pick another window.
    const json* focused = nullptr;
    for (const auto& window : windows["ok"]) {
      if (window.value("active", false)) {
        focused = &window;
        break;
      }
    }
    if (focused == nullptr) {
      for (const auto& window : windows["ok"]) {
        if (window.value("focused", false)) {
          focused = &window;
          break;
        }
      }
    }
    if (focused == nullptr) {
      return 0;
    }

    const std::string column = left ? "window-focus-or-output-left" : "window-focus-or-output-right";
    std::string action = column;
    if (focused->value("tabbed", false) && focused->value("column", -1) >= 0) {
      const int index = focused->value("tab_index", -1);
      int tabs = 0;
      for (const auto& window : windows["ok"]) {
        if (window.value("tabbed", false)
            && window.value("workspace", "") == focused->value("workspace", "")
            && window.value("column", -1) == focused->value("column", -1)) {
          ++tabs;
        }
      }
      if ((left && index > 0) || (!left && index + 1 < tabs)) {
        action = left ? "column-focus-tab-previous" : "column-focus-tab-next";
      }
    }

    if (!request(path, {{"cmd", "action"}, {"action", action}})) {
      return 1;
    }
    return 0;
  }
} // namespace

int main(int argc, char** argv) {
  if (argc != 2 || (std::strcmp(argv[1], "left") != 0 && std::strcmp(argv[1], "right") != 0)) {
    std::fputs("usage: umbriel-focus-or-tab <left|right>\n", stderr);
    return 2;
  }
  return run(argv[1]);
}
