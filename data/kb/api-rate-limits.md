---
title: API rate limits
product: developer
---
# API rate limits

The Brightdesk REST API is rate limited per account.

## Limits by plan
- Starter: no API access
- Team: 100 requests per minute
- Business: 500 requests per minute
- Enterprise: 2,000 requests per minute

## When you exceed the limit
The API returns HTTP 429 with error code E429 and a Retry-After header that says how many seconds to wait. Clients should wait at least that long, then retry with exponential backoff.

## Best practices
Use webhooks instead of polling, request up to 100 records per page, and cache data that rarely changes such as agent lists.
