[user]
    email = "sam@sammohr.dev"
[credential "https://github.com"]
    helper =
    helper = "!f() { test \"$1\" = get && printf 'username=x-access-token\\npassword=%s\\n' \"$(cat \"$HOME/.config/gh/personal-pat\")\"; }; f"
