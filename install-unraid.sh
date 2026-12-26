#!/bin/bash
# KronSynq, installationshjälp 1. Förbereder endast en ny installation.
set -Eeuo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
unset CDPATH

stoppa() {
    printf 'Stopp. %s\n' "$*" >&2
    exit 1
}

kanal=${1:-stable}
(( $# <= 2 )) || stoppa "Använd stable eller dev och eventuellt en port."
case "$kanal" in
    stable)
        namn=kronsynq
        standardport=8316
        version=v1.0.0
        url=https://github.com/Jfb3rg/KronSynq/releases/download/v1.0.0/kronsynq.xml
        summa=17383cb00fb5f4f8ef06f792134761d0ebce28e510968d8f99d731363f5db2f8
        ;;
    dev)
        namn=kronsynq-dev
        standardport=8315
        version=dev
        url=https://raw.githubusercontent.com/Jfb3rg/KronSynq/1dff6460c6b3c3a0bc2f61b94dcceb90d12665b9/unraid/kronsynq-dev.xml
        summa=59de28fbbbc6e0d19d69f97d1b725ccaa2167df92f9ad20768dc847b08dda187
        ;;
    -h|--help)
        echo "Använd bash install-unraid.sh [stable|dev] [port]. Standard är stable. Du startar själv containern i Unraid."
        exit 0
        ;;
    *) stoppa "Okänt val. Använd stable eller dev." ;;
esac

port=${2-$standardport}
[[ "$port" =~ ^[1-9][0-9]{3,4}$ ]] && (( port >= 1024 && port <= 65535 )) ||
    stoppa "Välj ett portnummer mellan 1024 och 65535."
if [[ "$port" != "$standardport" && ( "$port" == 8315 || "$port" == 8316 ) ]]; then
    stoppa "Porten är reserverad för den andra versionen av KronSynq."
fi

bas=/boot/config/plugins/dockerMan
mallar=$bas/templates-user
mall=$mallar/my-$namn.xml
appdata=/mnt/user/appdata
data=$appdata/$namn
tmp=
utkast=
ny_mapp=
klart=0
identitet() { stat -c '%d:%i' -- "$1"; }
finns() { [[ -e "$1" || -L "$1" ]]; }

# Ta aldrig bort befintliga mallar, mappar med innehåll eller utbytta mappar.
avsluta() {
    local kod=$?
    trap - EXIT ERR
    set +e
    if [[ -n "$tmp" ]]; then rm -f -- "$tmp"; fi
    if [[ -n "$utkast" ]]; then rm -f -- "$utkast"; fi
    if (( ! klart )) && [[ -n "$ny_mapp" ]] && ! finns "$mall" &&
       [[ ! -L "$data" && "$(identitet "$data")" == "$ny_mapp" ]]; then
        rmdir -- "$data" 2>/dev/null || echo "Mappen lämnades kvar. Kontrollera $data." >&2
    fi
    exit "$kod"
}
trap avsluta EXIT
trap 'stoppa "Förberedelsen avbröts. Kontrollera ledigt utrymme och skrivskydd."' ERR
trap 'exit 130' INT TERM HUP

[[ -f /etc/unraid-version ]] || stoppa "Öppna Terminal i Unraids webbgränssnitt."
(( EUID == 0 )) || stoppa "Öppna Unraids terminal som administratör."
for verktyg in docker mountpoint realpath mktemp curl sha256sum sed stat mkdir mv chown rm rmdir; do
    command -v "$verktyg" >/dev/null || stoppa "Verktyget $verktyg saknas i Unraid."
done
mountpoint -q /mnt/user && [[ -d /mnt/user/appdata ]] ||
    stoppa "Starta arrayen och kontrollera att utdelningen appdata finns."
[[ -d /boot/config/plugins ]] ||
    stoppa "Kontrollera att Unraids startdisk är tillgänglig och att Docker har aktiverats."
# Exklusiva utdelningar i Unraid kan peka direkt på en monterad pool.
verklig=$(realpath -e -- "$appdata") || stoppa "Kontrollera sökvägen till appdata."
if [[ "$verklig" != "$appdata" ]]; then
    pool=${verklig%/*}
    [[ "${pool%/*}" == /mnt && "$verklig" == "$pool/appdata" ]] && mountpoint -q "$pool" ||
        stoppa "appdata pekar inte på en monterad lagringspool."
    data=$verklig/$namn
fi

kontrollera_mal() {
    for stig in /mnt/user /boot /boot/config /boot/config/plugins "$bas" "$mallar"; do
        [[ ! -L "$stig" ]] || stoppa "$stig är en symbolisk länk. Kontrollera sökvägen."
    done
    [[ "$(realpath -e -- "$appdata")" == "$verklig" ]] || stoppa "Utdelningen appdata ändrades."
    for fil in "$mall" "$mallar/$namn.xml"; do
        if [[ -L "$fil" ]]; then stoppa "$fil är en länk. Kontrollera sökvägen."; fi
        if finns "$fil"; then stoppa "Mallen $fil finns redan. Kontrollera Template under Docker."; fi
    done
    if finns "$data"; then
        stoppa "$data finns redan. Inget skrivs över. Kontrollera sökvägen och behåll eventuella tidigare uppgifter."
    fi
}
upptagen() {
    stoppa "Port $port är upptagen. Kör kommandot igen med en annan port enligt README. Inga tjänster stoppas."
}
lokal_docker() { docker --host unix:///var/run/docker.sock "$@"; }
kontrollera_docker() {
    local idn info rad lyssnare
    lokal_docker info >/dev/null 2>&1 ||
        stoppa "Docker svarar inte. Kontrollera Settings → Docker → Enable Docker."
    idn=$(lokal_docker container ls -aq --no-trunc) || stoppa "Kunde inte läsa containerlistan."
    if [[ -n "$idn" ]]; then
        # Även stoppade containrar och portbindningar utan docker-proxy.
        local -a lista
        mapfile -t lista <<< "$idn"
        info=$(lokal_docker container inspect --format '{{println .Name}}{{range $key, $bindings := .HostConfig.PortBindings}}{{range $bindings}}{{println $key .HostPort}}{{end}}{{end}}' "${lista[@]}") ||
            stoppa "Kunde inte kontrollera Docker. Försök igen."
        while IFS= read -r rad; do
            case "$rad" in
                "/$namn") stoppa "Containern $namn finns redan. Kontrollera även stoppade containrar." ;;
                */tcp" $port") upptagen ;;
            esac
        done <<< "$info"
    fi
    if command -v ss >/dev/null; then
        lyssnare=$(ss -H -ltn "sport = :$port") || stoppa "Kunde inte kontrollera port $port."
        [[ -z "$lyssnare" ]] || upptagen
    else
        # Utan ss står porten i hex och TCP-lyssnare har tillstånd 0A.
        local hex tabell adress status
        printf -v hex '%04X' "$port"
        for tabell in /proc/net/tcp /proc/net/tcp6; do
            if [[ "$tabell" == */tcp6 && ! -e "$tabell" ]]; then continue; fi
            [[ -r "$tabell" ]] || stoppa "Kunde inte kontrollera port $port."
            while read -r _ adress _ status _; do
                if [[ "$status" == 0A && "$adress" == *:"$hex" ]]; then upptagen; fi
            done < "$tabell"
        done
    fi
}

kontrollera_mal
kontrollera_docker
echo "Hämtar och kontrollerar mallen för $namn ($version) …"
tmp=$(mktemp /tmp/kronsynq.XXXXXXXX)
curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 45 --retry 2 "$url" -o "$tmp" ||
    stoppa "Kunde inte hämta mallen från GitHub. Kontrollera internetanslutningen."
printf '%s  %s\n' "$summa" "$tmp" | sha256sum -c - >/dev/null ||
    stoppa "Mallens kontrollsumma är fel. Hämta installationskommandot på nytt från projektets README."

kontrollera_mal
kontrollera_docker
mkdir -p -- "$mallar"
utkast=$(mktemp "$mallar/.kron-XXXXXXXX")
sed -e "s|ghcr.io/jfb3rg/kronsynq:latest|ghcr.io/jfb3rg/kronsynq:$version|" \
    -e "/Type=\"Port\"/s/$standardport/$port/g" "$tmp" > "$utkast"
mkdir -m 0700 -- "$data" || stoppa "Kan inte skapa en ny datamapp. Kontrollera appdata."
ny_mapp=$(identitet "$data")
# Byt bara ägare på den nya katalogen. Följ inga länkar och ändra inga filer.
(
    cd -P -- "$data" || stoppa "Kan inte läsa datamappen."
    [[ "$PWD" == "$data" && "$(identitet .)" == "$ny_mapp" && "$(stat -c '%u:%a' .)" == "0:700" ]] ||
        stoppa "Kunde inte bekräfta den nya datamappen."
    chown 1000 . || stoppa "Kunde inte ge KronSynq åtkomst till datamappen."
) || exit 1
[[ ! -L "$data" && "$(identitet "$data")" == "$ny_mapp" ]] || stoppa "Datamappen ändrades."
[[ "$(stat -c '%u:%a' "$data")" == "1000:700" ]] || stoppa "Datamappens behörigheter kunde inte verifieras."
mv -nT -- "$utkast" "$mall" || stoppa "Kunde inte spara mallen på startdisken."
if finns "$utkast"; then stoppa "Mallen finns redan. Ingen mall skrevs över."; fi
utkast=
klart=1
echo "Klart! Öppna Docker → Add Container → Template → $namn."
echo "Kontrollera port $port och mappen $appdata/$namn. Välj Apply och sedan Done."
echo "Välj WebUI via ikonen och skapa ditt konto direkt i ditt lokala nät."
