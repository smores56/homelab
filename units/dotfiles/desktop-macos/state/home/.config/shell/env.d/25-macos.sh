# shellcheck shell=sh
# Shells and the fish bridge expect brew on PATH even when not a login shell.
# It goes after the system paths, so a brew tool never shadows a mise one.
case ":$PATH:" in
  *:/opt/homebrew/bin:*) ;;
  *) [ -d /opt/homebrew/bin ] && PATH=$PATH:/opt/homebrew/bin:/opt/homebrew/sbin ;;
esac
export PATH
# Without admin, a cask cannot replace a bundle in /Applications.
export HOMEBREW_CASK_OPTS="--appdir=$HOME/Applications"
