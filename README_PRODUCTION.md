# Hotel Miner Pipeline v2.0

This repository contains the production-ready implementation of the Hotel Miner data pipeline. Refer to AGENTS.md for the full system architecture and operational guide.

## Quick Start

1. Install dependencies: pip install -r requirements.txt
2. Copy environment template: cp env.example .env.local
3. Populate secrets (OPENAI_API_KEY) and configuration overrides.
4. Run the pipeline: python -m src.hotelmine.app --help

## Key Directories

- src/hotelmine/ - Core package implementation
- docs/schema/ - JSON schema used for output validation
- results/ - Output directory for pipeline runs (includes traces/ for per-account debugging)
- tests/ - Automated test suite (integration with real data only)

## Support

Contact the ACVB data engineering team for operational support and key rotation.