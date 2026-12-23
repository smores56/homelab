# shellcheck shell=sh
# Shells and the fish bridge keep the existing /opt/homebrew bin fallback even
# when not a login shell. It goes after the system paths, so a homebrew tool
# never shadows a mise one.
case ":$PATH:" in
  *:/opt/homebrew/bin:*) ;;
  *) [ -d /opt/homebrew/bin ] && PATH=$PATH:/opt/homebrew/bin:/opt/homebrew/sbin ;;
esac
export PATH
