---
allow_override: false
description: 'Intent guard: No deletes'
enabled: true
id: intent_guard_ab629494
name: No deletes
priority: 50
response_type: natural_language
triggers:
  case_sensitive: false
  keywords:
  - delete
  - remove
  operator: or
  target: intent
type: intent_guard
---

Deleting is not allowed.