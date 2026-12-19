"""Purge Cloudflare's cache for the voice-table hosts (best effort). Token: CLOUDFLARE_API_TOKEN from the gamestry env
file (needs Zone > Cache Purge); zone: CF_ARTISENS_ZONE_ID from advisory's .env. Never prints secrets.
Not required for a fresh UI: advisory sends `cache-control: no-cache` for its UI files, so Cloudflare revalidates."""
import json
import sys
import urllib.error
import urllib.request


def val(path, key):
    try:
        for line in open(path):
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        return None


env_file, adv_env, *hosts = sys.argv[1:]
tok, zone = val(env_file, "CLOUDFLARE_API_TOKEN"), val(adv_env, "CF_ARTISENS_ZONE_ID")
if not tok or not zone:
    sys.exit("purge: skipped (no CLOUDFLARE_API_TOKEN or CF_ARTISENS_ZONE_ID)")
req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/zones/{zone}/purge_cache", method="POST",
                             data=json.dumps({"hosts": hosts}).encode(),
                             headers={"Authorization": "Bearer " + tok, "content-type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=20) as r:
        print(f"purge: ok ({', '.join(hosts)})")
except urllib.error.HTTPError as e:
    print(f"purge: refused ({e.code}); the token needs Zone > Cache Purge. The UI is still fresh: it is served no-cache.")
except OSError as e:
    print(f"purge: failed ({type(e).__name__})")
