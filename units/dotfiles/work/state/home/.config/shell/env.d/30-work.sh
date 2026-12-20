# shellcheck shell=sh
export SDLC_REPO=smohr-blitzy/ai-sdlc-state
# Work clones are flat in ~/Blitzy (repos_depth = 1), the tool checkout
# included; the ledger is a bare state repo, not a clone.
export SDLC_CHECKOUT="$HOME/Blitzy/ai-sdlc"

# Docker Desktop's user-mode CLI links, which it would otherwise append to
# config.fish inside the checkout.
case ":$PATH:" in
  *:"$HOME/.docker/bin":*) ;;
  *) [ -d "$HOME/.docker/bin" ] && PATH=$PATH:$HOME/.docker/bin ;;
esac
export PATH
