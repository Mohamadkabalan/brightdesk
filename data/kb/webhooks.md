---
title: Webhooks
product: developer
---
# Webhooks

Webhooks send an HTTP POST to your URL when events happen, such as ticket.created or ticket.solved.

## Security
Every webhook includes an X-Brightdesk-Signature header: an HMAC-SHA256 of the request body using your webhook secret. Always verify the signature before trusting the payload.

## Retries
If your endpoint does not return a 2xx status within 10 seconds, Brightdesk retries with exponential backoff for up to 24 hours. After that the event is dropped and the webhook is marked as failing in Settings > Developers > Webhooks.
