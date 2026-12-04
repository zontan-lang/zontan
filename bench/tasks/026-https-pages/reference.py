import json
import os
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CERTIFICATE_EXIT = 3


class Failure(Exception):
    pass


class CertificateProblem(Exception):
    pass


def trust_only(path):
    try:
        context = ssl.create_default_context(cafile=path)
    except FileNotFoundError as error:
        raise Failure(f"{path}: {error.strerror}")
    except ssl.SSLError as error:
        raise CertificateProblem(f"{path}: {error}")
    if not context.get_ca_certs():
        raise CertificateProblem(f"{path}: no certificate found")
    return context


def get_page(url, context, token):
    request = Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, context=context, timeout=15) as response:
            return response.read().decode("utf-8", "replace")
    except HTTPError as error:
        raise Failure(f"GET {url}: status {error.code}")
    except URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise CertificateProblem(f"{url}: {error.reason.verify_message}")
        raise Failure(f"GET {url}: {error.reason}")
    except OSError as error:
        raise Failure(f"GET {url}: {error}")


def entry(url, raw):
    valid = (isinstance(raw, dict) and isinstance(raw.get("name"), str)
             and all(isinstance(raw.get(key), int) and not isinstance(raw.get(key), bool) for key in ("id", "qty")))
    if not valid:
        raise Failure(f"{url}: an item has a missing or wrongly typed field")
    return raw["id"], raw["name"], raw["qty"]


def parse_page(url, body):
    try:
        document = json.loads(body)
    except ValueError:
        raise Failure(f"{url}: body is not JSON")
    if not isinstance(document, dict) or not isinstance(document.get("items"), list):
        raise Failure(f"{url}: no items list")
    following = document.get("next")
    if following is not None and not isinstance(following, str):
        raise Failure(f"{url}: next is neither a string nor null")
    return [entry(url, raw) for raw in document["items"]], following


def collect(first_url, context, token):
    items = []
    url = first_url
    while url is not None:
        page, url_after = parse_page(url, get_page(url, context, token))
        items += page
        url = url_after
    return items


def main():
    if len(sys.argv) != 4 or sys.argv[1] != "--ca":
        print("usage: pages --ca <pem_file> <url>", file=sys.stderr)
        return 2
    try:
        token = os.environ.get("API_TOKEN")
        if not token:
            raise Failure("set API_TOKEN to the bearer token")
        items = collect(sys.argv[3], trust_only(sys.argv[2]), token)
    except CertificateProblem as problem:
        print(f"certificate: {problem}", file=sys.stderr)
        return CERTIFICATE_EXIT
    except Failure as failure:
        print(f"error: {failure}", file=sys.stderr)
        return 1
    lines = [f"{number} {name} {qty}" for number, name, qty in items]
    lines.append(f"total: {len(items)} items, {sum(qty for _, _, qty in items)} units")
    sys.stdout.write("".join(line + "\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
