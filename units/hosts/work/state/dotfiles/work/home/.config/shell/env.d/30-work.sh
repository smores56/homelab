# shellcheck shell=sh
export SDLC_REPO=smohr-blitzy/ai-sdlc-state

# Docker Desktop's user-mode CLI links, which it would otherwise append to
# config.fish inside the checkout.
case ":$PATH:" in
  *:"$HOME/.docker/bin":*) ;;
  *) [ -d "$HOME/.docker/bin" ] && PATH=$PATH:$HOME/.docker/bin ;;
esac
export PATH
