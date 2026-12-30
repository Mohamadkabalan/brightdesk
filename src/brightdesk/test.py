"""Section 3.2: a first httpx2 request, answered by a ten-line fake server."""

import httpx2


def handler(request: httpx2.Request) -> httpx2.Response:
    """Pretend to be the Brightdesk API: look at the request, return a response."""
    if request.headers.get("authorization") != "Bearer sk-test-123":  # Check the API key
        return httpx2.Response(401, json={"error": {"code": "unauthorized"}})
    if request.url.path == "/v1/tickets/T-1003":  # One known ticket
        return httpx2.Response(200, json={"id": "T-1003", "subject": "429 errors from API"})
    return httpx2.Response(404, json={"error": {"code": "not_found"}})  # Everything else


def main() -> None:
    with httpx2.Client(  # A Client holds settings and a pool of reusable connections
        base_url="https://api.brightdesk.example/v1",  # Prefix for every relative URL
        headers={"Authorization": "Bearer sk-test-123"},  # Sent with every request
        timeout=httpx2.Timeout(10.0, connect=3.0),  # 3 s to connect, 10 s for the rest
        transport=httpx2.MockTransport(handler),  # Route requests to `handler`, not the network
    ) as client:  # Leaving the block closes the connections
        response = client.get(
            "/tickets/T-1003"
        )  # GET https://api.brightdesk.example/v1/tickets/T-1003
        print(response.status_code)  # 200
        print(response.headers["content-type"])  # httpx2 set this because we passed json=
        print(response.json())  # Decode the JSON body into a dict
        missing = client.get("/tickets/T-9999", params={"expand": "notes"})  # Query string
        print(missing.request.url)  # The exact URL that was "sent"
        try:
            missing.raise_for_status()  # Raises for 4xx/5xx, returns the response otherwise
        except httpx2.HTTPStatusError as exc:
            print(f"{exc.response.status_code} -> {exc.response.json()['error']['code']}")


if __name__ == "__main__":
    main()
