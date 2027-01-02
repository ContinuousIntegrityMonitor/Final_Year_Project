"""Versioned event schema contract (T-02; owned by Fasih)."""

# Written into every event. Changes when the shape of an event changes.
SCHEMA_VERSION = 1

# Revision of the validation rules for that shape.
# 1.0.1: canonical JSON rejects strings that are not valid Unicode text; an artefact may only
#        carry the identifiers of its own type; a timestamp must be a real date and time.
# 1.1.0: fields and payloads added, all optional for existing writers (docs/CONTRACT_V1_1.md):
#        MCP behaviour response_bytes, session_id + seq, argument_shape_digest, value_classes;
#        MCP artefact `record` (baseline, session, pin) with McpSessionPayload and McpPinPayload;
#        MCP integrity `detail`; tool descriptor `tool_digest`; alert payloads validated by code;
#        artefact type `monitor`. Every 1.0 payload still validates, so SCHEMA_VERSION stays 1.
# 1.2.0: blocking mode (T-29): MCP artefact record "offer" (McpOfferPayload), and the optional
#        `approved` on McpPinPayload. Every 1.1 payload still validates.
# 1.4.0: updates and rollback (T-29): MCP artefact record "version" (McpVersionPayload).
# 1.5.0: one list of held steps (T-29): signed record "step_answer"; a rule can name
#        most_records and most_records_in_chat. Every 1.4 payload still validates.
CONTRACT_VERSION = "1.5.0"
