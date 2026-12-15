# shellcheck shell=bash

TURNABLE_VK_NAME=xvei-turnable-vk
TURNABLE_VK_DIR="/usr/local/lib/$TURNABLE_VK_NAME"
TURNABLE_VK_SETTINGS="$TURNABLE_DIR/vk-bot.json"
TURNABLE_VK_UNITS=/etc/systemd/system

_vk_bot_ready() {
    if [ "$TURNABLE_VK_NAME" = xvei-vk-turn-vk ]; then
        xvei_owns vk-turn-vless || xvei_owns vk-turn-wireguard || die "set up vk-turn-proxy first"
    else
        [ -f "$XVEI_MARKERS/turnable" ] && [ -f "$TURNABLE_CONFIG" ] || die "set up Turnable first"
    fi
}

_vk_bot_locked() {
    if [ "$TURNABLE_VK_NAME" = xvei-vk-turn-vk ]; then vk_turn_locked "$@"
    else turnable_locked "$@"; fi
}

vk_turn_vk_command() {
    local TURNABLE_VK_NAME=xvei-vk-turn-vk
    local TURNABLE_VK_DIR=/usr/local/lib/xvei-vk-turn-vk TURNABLE_DIR="$VK_TURN_DIR"
    local TURNABLE_VK_SETTINGS=/etc/xvei-vk-turn-vk.json
    if [ "${1:-}" = remove ]; then
        require_root
        vk_turn_locked turnable_vk_remove
    else
        turnable_vk_command "$@"
    fi
}

turnable_vk_command() {
    require_root
    case "${1:-status}" in
        init)
            _vk_bot_ready || return 1
            if [ ! -e "$TURNABLE_VK_SETTINGS" ]; then
                (umask 077; set -o noclobber; cat > "$TURNABLE_VK_SETTINGS" <<'EOF'
{
  "group_id": 0,
  "user_id": 0,
  "token": "",
  "zip_password": ""
}
EOF
                ) || return 1
            fi
            if [ "$TURNABLE_VK_NAME" = xvei-vk-turn-vk ]; then
                log "configure $TURNABLE_VK_SETTINGS, then run: xvei vk-turn-vk enable"
            else
                log "configure $TURNABLE_VK_SETTINGS, then run: xvei turnable-vk enable"
            fi
            ;;
        enable)  _vk_bot_locked _turnable_vk_enable ;;
        disable) _vk_bot_locked turnable_vk_disable ;;
        status)  systemctl is-active "$TURNABLE_VK_NAME.service" ;;
        *)       die "usage: xvei ${TURNABLE_VK_NAME#xvei-} [init|enable|disable|status]" ;;
    esac
}

_turnable_vk_enable() {
    local python venv bot_args= control_args= control_home=yes description=Turnable
    _vk_bot_ready || return 1
    [ -f "$TURNABLE_VK_SETTINGS" ] && [ ! -L "$TURNABLE_VK_SETTINGS" ] \
        || die "run: xvei turnable-vk init"
    python="$(find_python)" || return 1
    "$python" "$XVEI_ROOT/pyengine/turnable_vk.py" "$TURNABLE_VK_SETTINGS" --check || return 1

    install -d -m 755 -o root -g root "$TURNABLE_VK_DIR" || return 1
    venv="$TURNABLE_VK_DIR/venv"
    if [ ! -x "$venv/bin/pip" ]; then
        if ! "$python" -m venv "$venv"; then
            detect_pkg
            [ "$_PKG" = apt-get ] || die "install venv support for $python and retry"
            pkg_install python3-venv && "$python" -m venv "$venv" || return 1
        fi
    fi
    "$venv/bin/python" -m pip --isolated install --only-binary=:all: pyzipper==0.4.0 || return 1
    id "$TURNABLE_VK_NAME" >/dev/null 2>&1 || useradd --system --user-group --no-create-home \
        --shell /sbin/nologin "$TURNABLE_VK_NAME" || return 1
    chown root:"$TURNABLE_VK_NAME" "$TURNABLE_VK_SETTINGS" && chmod 640 "$TURNABLE_VK_SETTINGS" \
        || return 1
    install -m 644 "$PYENGINE/turnable_vk.py" "$PYENGINE/turnable_control.py" "$TURNABLE_VK_DIR/" \
        || return 1
    if [ "$TURNABLE_VK_NAME" = xvei-vk-turn-vk ]; then
        bot_args=" --vk-turn"
        control_args=" \"$XVEI_ROOT/xvei.sh\""
        # A local XVEI checkout may be in an administrator's home directory.
        control_home=read-only
        description=vk-turn-proxy
    fi

    cat > "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.service" <<EOF || return 1
[Unit]
Description=$description VK community bot
Wants=network-online.target
After=network-online.target $TURNABLE_VK_NAME.socket
Requires=$TURNABLE_VK_NAME.socket

[Service]
User=$TURNABLE_VK_NAME
Group=$TURNABLE_VK_NAME
ExecStart=$venv/bin/python -I $TURNABLE_VK_DIR/turnable_vk.py $TURNABLE_VK_SETTINGS$bot_args
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
    cat > "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.socket" <<EOF || return 1
[Unit]
Description=$description VK local control socket

[Socket]
ListenStream=/run/$TURNABLE_VK_NAME.sock
Accept=yes
SocketUser=root
SocketGroup=$TURNABLE_VK_NAME
SocketMode=0660
MaxConnections=4
RemoveOnStop=yes
EOF
    cat > "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME@.service" <<EOF || return 1
[Unit]
Description=$description VK local operation

[Service]
Type=oneshot
ExecStart=$python -I $TURNABLE_VK_DIR/turnable_control.py$control_args
StandardInput=socket
StandardOutput=socket
StandardError=journal
TimeoutStartSec=90
NoNewPrivileges=yes
ProtectSystem=full
ReadWritePaths=$TURNABLE_DIR
ProtectHome=$control_home
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
EOF

    systemctl daemon-reload && systemctl enable "$TURNABLE_VK_NAME.service" \
        && systemctl restart "$TURNABLE_VK_NAME.service" \
        && check_service "$TURNABLE_VK_NAME.service"
}

turnable_vk_disable() {
    [ -f "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.service" ] || return 0
    systemctl disable --now "$TURNABLE_VK_NAME.service" && systemctl stop "$TURNABLE_VK_NAME.socket"
}

turnable_vk_remove() {
    [ -f "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.service" ] || return 0
    turnable_vk_disable || return 1
    rm -f "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.service" \
        "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME.socket" "$TURNABLE_VK_UNITS/$TURNABLE_VK_NAME@.service"
    systemctl daemon-reload || return 1
    rm -rf "$TURNABLE_VK_DIR"
    if [ -f "$TURNABLE_VK_SETTINGS" ]; then
        chown root:root "$TURNABLE_VK_SETTINGS" && chmod 600 "$TURNABLE_VK_SETTINGS"
    fi
}
