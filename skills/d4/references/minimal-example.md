# Minimal D4 Example

```yaml
schema_version: "1.0"
system:
  id: SYS-DEMO
  name: "Demo System"
  render_targets:
    - format: mermaid
      output: docs/domains/delivery/control-plane/architecture/L1.mmd
      zoom_level: 1
    - format: mermaid
      output: docs/domains/delivery/control-plane/architecture/L2.mmd
      zoom_level: 2
  containers:
    - id: SYS-DEMO.CNT-API
      name: "Demo API"
      type: service
      tech_stack: ["Python"]
      components:
        - id: SYS-DEMO.CNT-API.CMP-ROUTER
          name: "Router"
          type: module
  externals:
    - id: EXT-PAYMENTS
      name: "Payments Provider"
      type: external_saas
  relationships:
    - id: REL-API-PAYMENTS-01
      source: SYS-DEMO.CNT-API.CMP-ROUTER
      target: EXT-PAYMENTS
      label: "Send payment"
      protocol: "HTTPS"
      sync: true
```

Annotate the implementation with
`@arch-id: SYS-DEMO.CNT-API.CMP-ROUTER` and the test with
`Test_REL_API_PAYMENTS_01_...`.
