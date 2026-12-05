"""DriftWatch - Skill Drift Maintenance Layer.

Continuous re-verification for agent skills across model updates, with an SLA.
Seven modules (M1-M7) exactly as specified in the implementation plan:

- M1 adapters      driftwatch.m1_adapters
- M2 suite         driftwatch.m2_suite
- M3 execution     driftwatch.m3_execution
- M4 watch         driftwatch.m4_watch
- M5 drift engine  driftwatch.m5_drift
- M6 reporting     driftwatch.m6_reporting
- M7 control plane driftwatch.m7_control
"""

__version__ = "0.1.0"
