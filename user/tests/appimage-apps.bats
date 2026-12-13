#!/usr/bin/env bats
# The Obsidian and GIMP AppImage launchers: the static desktop integration,
# then the install path against a fixture feed. Nothing here launches an app or
# reaches the network.
load helpers

setup() {
    [ "$(uname -s)" = Linux ] || skip "the launchers are Linux-only"
    case $(uname -m) in
        x86_64) arch=x86_64; gimp_arch=x86_64 ;;
        aarch64 | arm64) arch=arm64; gimp_arch=aarch64 ;;
        *) skip "no AppImage fixture for $(uname -m)" ;;
    esac
    home=$BATS_TEST_TMPDIR/home
    bin=$BATS_TEST_TMPDIR/bin
    record=$BATS_TEST_TMPDIR/record
    asset=$BATS_TEST_TMPDIR/AppImage
    mkdir -p "$home/Applications" "$bin"
    printf '#!/bin/sh\nexit 0\n' >"$bin/notify-send"
    cat >"$asset" <<'APP'
#!/bin/sh
printf '%s\n' "$@" >"$RECORD.args"
printf 'tmp=%s\nextract=%s\n' "${TMPDIR:-}" "${APPIMAGE_EXTRACT_AND_RUN:-}" >"$RECORD.env"
APP
    chmod +x "$bin/notify-send" "$asset"
}

curl_stub() {
    script=$1
    cat >"$bin/curl" <<EOF
#!/bin/sh
$script
EOF
    chmod +x "$bin/curl"
}

@test "the desktop entries, icons and scheme handlers come from the desktop-linux group" {
    root=$dotfiles_root/desktop-linux
    run grep -qx 'Exec=obsidian %U' "$root/.local/share/applications/obsidian.desktop"
    assert_success
    run grep -qx 'TryExec=obsidian' "$root/.local/share/applications/obsidian.desktop"
    assert_success
    run grep -qx 'Icon=obsidian' "$root/.local/share/applications/obsidian.desktop"
    assert_success
    run grep -qx 'Exec=gimp %U' "$root/.local/share/applications/gimp.desktop"
    assert_success
    run grep -qx 'TryExec=gimp' "$root/.local/share/applications/gimp.desktop"
    assert_success
    run grep -qx 'Icon=gimp' "$root/.local/share/applications/gimp.desktop"
    assert_success
    for app in obsidian gimp; do
        run test -x "$root/.local/bin/$app"
        assert_success
    done
    for size in 32 64 128; do
        run test -f "$root/.local/share/icons/hicolor/${size}x${size}/apps/obsidian.png" || break
    done
    assert_success
    run test -f "$root/.local/share/icons/hicolor/512x512/apps/obsidian.png"
    assert_success
    for size in 32 64 128 256 512; do
        run test -f "$root/.local/share/icons/hicolor/${size}x${size}/apps/gimp.png" || break
    done
    assert_success
    run grep -qx 'x-scheme-handler/obsidian=obsidian.desktop' "$root/.config/mimeapps.list"
    assert_success
    run grep -qx 'image/x-xcf=gimp.desktop' "$root/.config/mimeapps.list"
    assert_success
    run grep -qx 'application/pdf=org.gnome.Evince.desktop' "$root/.config/mimeapps.list"
    assert_success
    # mise owns the launchers, entries and icons, not the downloaded files.
    run grep -q '"~/.local/bin/obsidian"' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
    run grep -q '"~/.local/bin/gimp"' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}

@test "Obsidian installs the latest AppImage after its published digest matches" {
    api=https://example.invalid/obsidian/latest
    feed=$BATS_TEST_TMPDIR/feed.json
    sha=$(sha256sum "$asset" | awk '{print $1}')
    suffix=
    [ "$arch" = arm64 ] && suffix=-arm64
    if [ "$arch" = arm64 ]; then
        other=Obsidian-9.9.9.AppImage
    else
        other=Obsidian-9.9.9-arm64.AppImage
    fi
    cat >"$feed" <<EOF
{"assets":[
 {"name":"$other","browser_download_url":"https://example.invalid/$other","digest":"sha256:wrong"},
 {"name":"Obsidian-9.9.9$suffix.AppImage","browser_download_url":"https://example.invalid/Obsidian-9.9.9$suffix.AppImage","digest":"sha256:$sha"}
]}
EOF
    curl_stub '
out= url=
while [ $# -gt 0 ]; do
    case $1 in
        -o) shift; out=$1 ;;
        -H|--retry|--proto) shift ;;
        -*) ;;
        *) url=$1 ;;
    esac
    shift
done
case $url in
    "$OBSIDIAN_RELEASE_API") cat "$FEED" ;;
    *) cp "$ASSET" "$out" ;;
esac'
    run env HOME="$home" XDG_CACHE_HOME="$home/.cache" RECORD="$record" \
        FEED="$feed" ASSET="$asset" OBSIDIAN_RELEASE_API="$api" \
        OBSIDIAN_APPIMAGE="$home/Applications/obsidian.AppImage" \
        OBSIDIAN_FUSE_LIB="$BATS_TEST_TMPDIR/no-fuse" PATH="$bin:$PATH" \
        sh "$dotfiles_root/desktop-linux/.local/bin/obsidian"
    assert_success
    run test -x "$home/Applications/obsidian.AppImage"
    assert_success
    run cat "$record.args"
    assert_output ''
    run grep -qx 'extract=1' "$record.env"
    assert_success
    run grep -qx "tmp=$home/.cache/obsidian" "$record.env"
    assert_success
}

@test "Obsidian's checksum mismatch installs nothing" {
    feed=$BATS_TEST_TMPDIR/feed.json
    suffix=
    [ "$arch" = arm64 ] && suffix=-arm64
    cat >"$feed" <<EOF
{"assets":[
 {"name":"Obsidian-9.9.9$suffix.AppImage","browser_download_url":"https://example.invalid/Obsidian-9.9.9$suffix.AppImage","digest":"sha256:wrong"}
]}
EOF
    curl_stub '
out= url=
while [ $# -gt 0 ]; do
    case $1 in
        -o) shift; out=$1 ;;
        -H|--retry|--proto) shift ;;
        -*) ;;
        *) url=$1 ;;
    esac
    shift
done
case $url in
    "$OBSIDIAN_RELEASE_API") cat "$FEED" ;;
    *) cp "$ASSET" "$out" ;;
esac'
    run env HOME="$home" XDG_CACHE_HOME="$home/.cache" RECORD="$record" \
        FEED="$feed" ASSET="$asset" OBSIDIAN_RELEASE_API=https://example.invalid/obsidian/latest \
        OBSIDIAN_APPIMAGE="$home/Applications/obsidian.AppImage" \
        PATH="$bin:$PATH" sh "$dotfiles_root/desktop-linux/.local/bin/obsidian"
    assert_failure
    assert_output --partial 'checksum mismatch'
    run test -e "$home/Applications/obsidian.AppImage"
    assert_failure
}

@test "Obsidian execs the image directly when FUSE 2 is present" {
    appimage=$home/Applications/obsidian.AppImage
    cp "$asset" "$appimage"
    chmod +x "$appimage"
    fuse_lib=$BATS_TEST_TMPDIR/libfuse.so.2
    : >"$fuse_lib"
    printf '#!/bin/sh\nexit 0\n' >"$bin/fusermount"
    chmod +x "$bin/fusermount"
    run env HOME="$home" XDG_CACHE_HOME="$home/.cache" RECORD="$record" \
        OBSIDIAN_APPIMAGE="$appimage" OBSIDIAN_FUSE_LIB="$fuse_lib" \
        PATH="$bin:$PATH" sh "$dotfiles_root/desktop-linux/.local/bin/obsidian" vault
    assert_success
    run cat "$record.args"
    assert_output 'vault'
    run grep -qx 'extract=' "$record.env"
    assert_success
}

@test "GIMP installs the newest stable AppImage after its checksum matches" {
    base=https://example.invalid/gimp
    series=$BATS_TEST_TMPDIR/series.html
    listing=$BATS_TEST_TMPDIR/listing.html
    sums=$BATS_TEST_TMPDIR/SHA256SUMS
    sha=$(sha256sum "$asset" | awk '{print $1}')
    cat >"$series" <<'EOF'
<a href="v2.10/">v2.10/</a>
<a href="v3.1/">v3.1/</a>
<a href="v3.2/">v3.2/</a>
EOF
    if [ "$gimp_arch" = x86_64 ]; then
        chosen=GIMP-3.2.8-1-x86_64.AppImage
        cat >"$listing" <<'EOF'
<a href="GIMP-3.1.0-x86_64.AppImage">GIMP-3.1.0-x86_64.AppImage</a>
<a href="GIMP-3.2.8-x86_64.AppImage">GIMP-3.2.8-x86_64.AppImage</a>
<a href="GIMP-3.2.8-1-x86_64.AppImage">GIMP-3.2.8-1-x86_64.AppImage</a>
<a href="GIMP-3.2.8-aarch64.AppImage">GIMP-3.2.8-aarch64.AppImage</a>
EOF
    else
        chosen=GIMP-3.2.8-aarch64.AppImage
        cat >"$listing" <<'EOF'
<a href="GIMP-3.2.8-x86_64.AppImage">GIMP-3.2.8-x86_64.AppImage</a>
<a href="GIMP-3.2.8-aarch64.AppImage">GIMP-3.2.8-aarch64.AppImage</a>
EOF
    fi
    printf '%s  %s\n' "$sha" "$chosen" >"$sums"
    curl_stub '
out= url=
while [ $# -gt 0 ]; do
    case $1 in
        -o) shift; out=$1 ;;
        --retry|--proto) shift ;;
        -*) ;;
        *) url=$1 ;;
    esac
    shift
done
case $url in
    "$GIMP_DOWNLOAD_BASE/") cat "$SERIES" ;;
    */v3.2/linux/) cat "$LISTING" ;;
    */v3.2/linux/SHA256SUMS) cat "$SUMS" ;;
    *) cp "$ASSET" "$out" ;;
esac'
    run env HOME="$home" XDG_CACHE_HOME="$home/.cache" RECORD="$record" \
        SERIES="$series" LISTING="$listing" SUMS="$sums" ASSET="$asset" \
        GIMP_DOWNLOAD_BASE="$base" GIMP_APPIMAGE="$home/Applications/gimp.AppImage" \
        GIMP_FUSE_LIB="$BATS_TEST_TMPDIR/no-fuse" PATH="$bin:$PATH" \
        sh "$dotfiles_root/desktop-linux/.local/bin/gimp"
    assert_success
    run test -x "$home/Applications/gimp.AppImage"
    assert_success
    run grep -qx 'extract=1' "$record.env"
    assert_success
    run grep -qx "tmp=$home/.cache/gimp" "$record.env"
    assert_success
}

@test "GIMP's checksum mismatch installs nothing" {
    series=$BATS_TEST_TMPDIR/series.html
    listing=$BATS_TEST_TMPDIR/listing.html
    sums=$BATS_TEST_TMPDIR/SHA256SUMS
    printf '<a href="v3.2/">v3.2/</a>\n' >"$series"
    chosen=GIMP-3.2.8-$gimp_arch.AppImage
    printf '<a href="%s">%s</a>\n' "$chosen" "$chosen" >"$listing"
    printf '%s  %s\n' deadbeef "$chosen" >"$sums"
    curl_stub '
out= url=
while [ $# -gt 0 ]; do
    case $1 in
        -o) shift; out=$1 ;;
        --retry|--proto) shift ;;
        -*) ;;
        *) url=$1 ;;
    esac
    shift
done
case $url in
    "$GIMP_DOWNLOAD_BASE/") cat "$SERIES" ;;
    */v3.2/linux/) cat "$LISTING" ;;
    */v3.2/linux/SHA256SUMS) cat "$SUMS" ;;
    *) cp "$ASSET" "$out" ;;
esac'
    run env HOME="$home" XDG_CACHE_HOME="$home/.cache" RECORD="$record" \
        SERIES="$series" LISTING="$listing" SUMS="$sums" ASSET="$asset" \
        GIMP_DOWNLOAD_BASE=https://example.invalid/gimp \
        GIMP_APPIMAGE="$home/Applications/gimp.AppImage" PATH="$bin:$PATH" \
        sh "$dotfiles_root/desktop-linux/.local/bin/gimp"
    assert_failure
    assert_output --partial 'checksum mismatch'
    run test -e "$home/Applications/gimp.AppImage"
    assert_failure
}
