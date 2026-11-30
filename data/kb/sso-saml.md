---
title: Single sign-on (SAML)
product: security
plan: enterprise
---
# Single sign-on (SAML)

SAML single sign-on is available on the Enterprise plan. Brightdesk works with Okta, Microsoft Entra ID, Google Workspace and any SAML 2.0 identity provider.

## Setting up SSO
1. In Brightdesk, open Settings > Security > Single sign-on and copy the ACS URL and Entity ID.
2. Create a SAML application in your identity provider using those values.
3. Upload your identity provider's metadata XML or paste its SSO URL and certificate.
4. Click "Test connection" before enforcing SSO for all agents.

## Troubleshooting
Error E401 means the SAML certificate has expired or does not match. Upload the new certificate from your identity provider under Settings > Security > Single sign-on.
Error E403 means the user's email domain is not on the allowed domains list.

## Enforcing SSO
When SSO is enforced, password login is disabled for agents. Account owners keep a password-based recovery login in case the identity provider is unavailable.
