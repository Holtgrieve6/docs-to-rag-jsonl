# Fictional Relay Guide

Relay is an original sample service used only by this offline fixture.

## Configure a client

Set the local endpoint before running a request.

```python
# This comment is not a Markdown heading.
client = RelayClient(endpoint="http://127.0.0.1:9000")
```

## Read the response

Check the status field before reading a returned body.
