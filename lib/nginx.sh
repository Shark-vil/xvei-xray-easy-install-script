# shellcheck shell=bash
# nginx fallback target for the vless-tls fallbacks: HTTP/1.1 on 127.0.0.1:8080,
# cleartext HTTP/2 (h2c) on 127.0.0.1:8081. Xray splits the two by ALPN.
# The vhost + optional static "camouflage" site come from the python engine
# (see pyengine/sites.py).

WEBROOT="/var/www/xvei-site"

# Debian/Ubuntu include sites-enabled/; RHEL/CentOS/Fedora have no such
# directory and only include conf.d/*.conf.
_nginx_site_path() {
    if [ -d /etc/nginx/sites-enabled ]; then
        echo "/etc/nginx/sites-enabled/xvei.conf"
    else
        echo "/etc/nginx/conf.d/xvei.conf"
    fi
}

_nginx_deploy_site() {
    local src; src="$(py site-assets 2>/dev/null)"
    if [ -n "$src" ] && [ -d "$src" ]; then
        log "deploying camouflage site from $(basename "$src")"
        rm -rf "$WEBROOT"
        mkdir -p "$WEBROOT"
        cp -rT "$src" "$WEBROOT" || return 1
        local u
        for u in www-data nginx http; do
            if id "$u" >/dev/null 2>&1; then chown -R "$u:" "$WEBROOT" 2>/dev/null; break; fi
        done
        find "$WEBROOT" -type f -exec chmod 644 {} + 2>/dev/null || true
        find "$WEBROOT" -type d -exec chmod 755 {} + 2>/dev/null || true
    fi
    return 0
}

# SELinux (CentOS/RHEL/Fedora): nginx may only bind ports labelled http_port_t
# (8081 is transproxy_port_t out of the box) and may not open outbound
# connections - which the reverse-proxy site needs - unless
# httpd_can_network_connect is on.
_nginx_selinux() {
    command -v getenforce >/dev/null 2>&1 || return 0
    [ "$(getenforce 2>/dev/null)" = "Enforcing" ] || return 0
    command -v semanage >/dev/null 2>&1 || pkg_install policycoreutils-python-utils || true
    if command -v semanage >/dev/null 2>&1; then
        local labelled p
        labelled="$(semanage port -l 2>/dev/null | awk '$1=="http_port_t" && $2=="tcp"')"
        for p in 8080 8081; do
            grep -qE "[ ,]$p(,|$)" <<<"$labelled" && continue
            log "SELinux: allowing nginx to listen on $p"
            semanage port -a -t http_port_t -p tcp "$p" 2>/dev/null \
                || semanage port -m -t http_port_t -p tcp "$p" 2>/dev/null || true
        done
    else
        warn "SELinux is enforcing but semanage is missing; nginx may fail to bind 8080/8081"
    fi
    if [ "$(state_get site.type)" = "proxy" ]; then
        setsebool -P httpd_can_network_connect 1 2>/dev/null || true
    fi
    [ -d "$WEBROOT" ] && restorecon -R "$WEBROOT" 2>/dev/null || true
}

nginx_setup() (
    ensure_bin nginx || return 1
    local site work changed=0 committed=0 restarted=0
    site="$(_nginx_site_path)"
    work="$(mktemp -d /etc/nginx/.xvei-site.XXXXXX)" || return 1
    trap '
        if [ "$changed" = 1 ] && [ "$committed" = 0 ]; then
            if [ -e "$work/previous" ] || [ -L "$work/previous" ]; then
                mv -fT "$work/previous" "$site" || { err "nginx rollback failed; backup: $work/previous"; exit 1; }
            else
                rm -f "$site"
            fi
            if [ -e "$work/default" ] || [ -L "$work/default" ]; then
                mv -fT "$work/default" "$NGINX_SITE_ENABLED" || { err "nginx rollback failed; backup: $work/default"; exit 1; }
            fi
            [ "$restarted" = 0 ] || systemctl restart nginx
        fi
        rm -rf "$work"
    ' EXIT
    log "writing nginx fallback vhost -> $site"
    py nginx-conf > "$work/new" || { err "failed to render nginx vhost"; return 1; }
    if [ -e "$site" ] || [ -L "$site" ]; then cp -a "$site" "$work/previous" || return 1; fi
    mv -fT "$work/new" "$site" || return 1
    changed=1
    # the stock default site would shadow the fallback; an adopted server's
    # nginx is left as it is
    if ! is_adopted && [ -e "$NGINX_SITE_ENABLED" ]; then
        mv -T "$NGINX_SITE_ENABLED" "$work/default" || return 1
    fi
    _nginx_selinux
    if nginx -t 2>/dev/null; then
        _nginx_deploy_site || return 1
        restarted=1
        systemctl restart nginx && check_service nginx || return 1
        committed=1
        systemctl enable nginx >/dev/null 2>&1 || true
    else
        err "nginx config test failed:"; nginx -t || true
        return 1
    fi
)

nginx_teardown() {
    # nothing to undo unless xvei's vhost is there
    [ -e /etc/nginx/sites-enabled/xvei.conf ] || [ -e /etc/nginx/conf.d/xvei.conf ] || return 0
    rm -f /etc/nginx/sites-enabled/xvei.conf /etc/nginx/conf.d/xvei.conf
    rm -rf "$WEBROOT"
    if ! is_adopted && [ -e "$NGINX_SITE_AVAILABLE" ] && [ ! -e "$NGINX_SITE_ENABLED" ]; then
        ln -s "$NGINX_SITE_AVAILABLE" "$NGINX_SITE_ENABLED"
    fi
    systemctl restart nginx && check_service nginx
}
