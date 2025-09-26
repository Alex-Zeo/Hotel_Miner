# Hotel Miner Pipeline v2.0 - AGENTS.md

## 🏗️ System Architecture & Agent Configuration

This document serves as the comprehensive system architecture reference, configuration management, and operational guide for the Hotel Miner Pipeline v2.0. It provides agents and developers with complete context for system design, data flows, and operational procedures.

---

## 📋 Table of Contents

1. [System Overview](#-system-overview)
2. [Architecture Components](#-architecture-components)
3. [Data Flow & Processing Pipeline](#-data-flow--processing-pipeline)
4. [Configuration Management](#-configuration-management)
5. [API Integration Points](#-api-integration-points)
6. [File & Directory Structure](#-file--directory-structure)
7. [Function & Class Reference](#-function--class-reference)
8. [Error Handling & Validation](#-error-handling--validation)
9. [Performance & Rate Limiting](#-performance--rate-limiting)
10. [Operational Procedures](#-operational-procedures)
11. [Security & Best Practices](#-security--best-practices)
12. [Troubleshooting](#-troubleshooting)

---

## 🔍 System Overview

**Hotel Miner Pipeline** is a sophisticated data mining system that extracts hotel booking information from conference and event websites using OpenAI's ChatGPT API with web search capabilities. The system processes event data from the Atlanta Convention & Visitors Bureau (ACVB) API and enriches it with real-time hotel availability and pricing information.

### 🎯 Core Mission

- **Always Fresh Data**: Fetch live event data from Atlanta API on every run
- **Web Search Only**: Use OpenAI's built-in `web_search` tool - no local scraping or synthetic data
- **Two-Stage Search**: Year-specific searches → year-agnostic searches with quality tracking
- **Production Ready**: Robust error handling, rate limiting, and data validation

### 📊 Key Metrics

- **Input**: ~200+ events from Atlanta API per run
- **Output**: Hotel blocks with pricing for each event
- **Processing**: 6 concurrent requests, 60 RPM rate limit
- **Quality**: Real web-sourced data with year match validation
- **Testing**: Real data only. Pulls FULL JSON feed and runs first 5 only to validate execution.

---

## 🏗️ Architecture Components

### **Core Modules**

#### 1. `HotelMinerPipeline` (run_pipeline.py)
**Purpose**: Main orchestrator controlling the entire data processing workflow
- **Location**: `/src/hotelmine/run_pipeline.py`
- **Responsibilities**:
  - Pipeline orchestration and flow control
  - Component initialization and configuration
  - Progress tracking and logging
  - Error handling and recovery

#### 2. `DataLoader` (data_loader.py)
**Purpose**: Handles input data acquisition from external APIs
- **Location**: `/src/hotelmine/data_loader.py`
- **Responsibilities**:
  - Fetch fresh data from Atlanta API
  - Data validation and transformation
  - Website domain resolution and inference
  - File-based data loading (JSON/CSV compatibility)

#### 3. `SearchAgent` (search_agent.py)
**Purpose**: OpenAI API integration for web-based hotel data retrieval
- **Location**: `/src/hotelmine/search_agent.py`
- **Responsibilities**:
  - Two-stage search strategy (year-specific → year-agnostic)
  - Enforces strict JSON-only responses with explicit schema guidance
  - OpenAI Responses API integration with web_search tool
  - JSON response parsing and validation
  - Real data validation (no synthetic generation)

#### 4. `HotelDataParser` (parser.py)
**Purpose**: Data parsing, validation, and normalization
- **Location**: `/src/hotelmine/parser.py`
- **Responsibilities**:
  - OpenAI response parsing and validation
  - Hotel data normalization and cleaning
  - Data completion percentage calculation
  - Schema validation and error reporting

#### 5. `RateLimiter` & `BatchProcessor` (rate_limiter.py)
**Purpose**: Concurrency control and batch processing
- **Location**: `/src/hotelmine/rate_limiter.py`
- **Responsibilities**:
  - Async semaphore-based rate limiting
  - Batch processing with error handling
  - Request rate management (6 concurrent, 60 RPM)
  - Progress callbacks and monitoring

#### 6. `OutputWriter` (output_writer.py)
**Purpose**: Result assembly and file management
- **Location**: `/src/hotelmine/output_writer.py`
- **Responsibilities**:
  - Atomic file writing with temporary files
  - Metadata tracking and statistics
  - Backup management and cleanup
  - Streaming output support

#### 7. `TraceWriter` (trace_writer.py)
**Purpose**: Persist per-account OpenAI traces for debugging
- **Location**: `/src/hotelmine/trace_writer.py`
- **Responsibilities**:
  - Store agent prompts, queries, and raw responses for each account
  - Capture merged parser outputs alongside stage-level runs
  - Organize trace files under `results/traces/` with timestamped names

---

## 📊 Data Flow & Processing Pipeline

### **Complete Pipeline Flow**

```
1. FETCH → 2. INITIALIZE → 3. VALIDATE → 4. PROCESS → 5. WRITE → 6. SUMMARY
     ↓           ↓            ↓            ↓           ↓           ↓
Atlanta API → Components → First 6 → All Accounts → JSON File → Statistics
     ↓           ↓            ↓            ↓           ↓           ↓
   JSON      Rate Limiter  Fail-Fast    Batch       Atomic     Processing
   Records    Search Agent  Check       Processing  Write      Metrics
              Parser        Success     With        With       Completion
                            Rate        Recovery    Backup     Rate
```

### **Two-Stage Search Strategy**

#### Stage 1: Year-Specific Search
- **Query Format**: `"EventName 2025 site:website.com hotel block"`
- **Purpose**: Find hotels for the exact target year
- **Success**: Sets `Hotel Page Year Match: true` if content on page matches requested year.

#### Stage 2: Year-Agnostic Search
- **Query Format**: `"EventName site:website.com hotel block"`
- **Purpose**: Find hotels without year constraints AND label them 
- **Success**: Sets `Hotel Page Year Match: false`

#### Stage 3: Merge results
- **Result**: Hotel list with `Hotel Page Year Match: true/false`
- **Handling**: Graceful degradation with error logging

---

## ⚙️ Configuration Management

### **Environment Variables**

#### General Settings
```bash
API_BASE_URL=               # Not currently used (Atlanta API hardcoded)
PORT=3000                   # Development server port
DEBUG=false                 # Debug logging flag
```

#### Agent Settings - Rate Limiting
```bash
AGENT_RATE_LIMIT=2.5           # Seconds between requests
AGENT_MAX_RATE_LIMIT=10.0      # Maximum rate limit
AGENT_MIN_RATE_LIMIT=1.0       # Minimum rate limit
AGENT_MAX_CONCURRENT=3         # Concurrent requests
AGENT_REQUESTS_PER_MINUTE=60   # Requests per minute
```

#### Agent Settings - Retry Logic
```bash
AGENT_MAX_RETRIES=1            # Maximum retry attempts
AGENT_RETRY_BACKOFF=5.0        # Backoff multiplier
```

#### Agent Settings - Timeouts
```bash
AGENT_PAGE_TIMEOUT=30          # Page load timeout (seconds)
AGENT_SEARCH_TIMEOUT=60        # Search timeout (seconds)
```

#### Agent Settings - Data Quality
```bash
AGENT_MIN_COMPLETION=25.0      # Minimum completion threshold (%)
AGENT_WARN_COMPLETION=50.0     # Warning completion threshold (%)
```

#### Agent Settings - Output
```bash
AGENT_PRETTY_JSON=false        # Pretty JSON formatting
AGENT_PROGRESS_FOOTER=true     # Include progress footer
```

#### Validation Settings
```bash
VALIDATION_SCHEMA_PATH=docs/schema/mined.schema.json
VALIDATION_QUALITY_CHECKS=true
VALIDATION_FAIL_ON_ERRORS=true
VALIDATION_VERBOSE=false
```

### **Configuration Loading**

```python
# Load all configurations
settings, agent_settings, validation_settings = get_all_settings()

# Validate agent settings
errors = validate_agent_settings(agent_settings)
if errors:
    raise ValueError(f"Configuration errors: {errors}")
```

Note:
- The pipeline now auto-loads environment variables from `env.local` (highest priority), then `.env.local`, then `.env`.
- Set `OPENAI_API_KEY` and other settings in `env.local` for local runs.

---

## 🔗 API Integration Points

### **Primary Data Source: Atlanta CVB API**

#### API Endpoint Configuration - CHANGE THE JSON FEED URL HERE
```markdown
**URL**: https://svfmo.atlanta.net/api/svmeetingindexdata.asp
**Authentication**: authval=@ACVBINTERNAL209383
**Method**: GET
**Response Format**: JSON with 'data' array
**Rate Limits**: None documented (respectful polling)
**Data Volume**: ~200 events per request
```

#### Response Structure
```json
{
  "data": [
    {
      "Accountname": "Organization Name",
      "Meetingname": "Event Name 2025",
      "Start_date": "2025-01-15T00:00:00",
      "End_date": "2025-01-18T00:00:00",
      "website": "https://organization.com",
      "MainWebsite": "organization.com",
      "Convention_Meeting_website": "https://meetings.organization.com"
    }
  ]
}
```

### **OpenAI API Integration**

#### API Configuration
```python
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
model = os.getenv("OPENAI_MODEL", "gpt-5")
```

#### Request Structure
```python
response = client.responses.create(
    model=model,
    input=[
        {
            "role": "system",
            "content": [{"type": "input_text", "text": system_prompt}]
        },
        {
            "role": "user",
            "content": [{"type": "input_text", "text": search_prompt}]
        }
    ],
    tools=[{"type": "web_search"}],
    tool_choice="auto",
    max_output_tokens=1500,
    timeout=60
)
```

---

## 📁 File & Directory Structure

### **Production Structure**
```
/Users/pluto/Event_Hotels/Hotel_Miner/
├── src/hotelmine/              # Core package
│   ├── __init__.py            # Package initialization
│   ├── app.py                 # CLI application entry point
│   ├── __main__.py            # Module execution support
│   ├── config.py              # Configuration management
│   ├── data_loader.py         # Atlanta API data fetching
│   ├── search_agent.py        # OpenAI API integration
│   ├── parser.py              # Data parsing & validation
│   ├── rate_limiter.py        # Rate limiting & batch processing
│   ├── output_writer.py       # Result file management
│   ├── logging.py             # Structured logging
│   ├── miner.py               # Data transformation utilities
│   └── year_matcher.py        # Year extraction & validation
├── tests/                     # Test suite
│   ├── fixtures/              # Test data files
│   │   ├── expected_output.json
│   │   ├── hotel_page_sample.html
│   │   └── sample_event_data.json
│   ├── test_app.py            # CLI tests
│   ├── test_agent.py          # Agent functionality tests
│   ├── test_data_loader.py    # Data loading tests
│   ├── test_integration.py    # Integration tests
│   ├── test_miner.py          # Miner utility tests
│   └── test_parser.py         # Parser tests
├── results/                   # Output directory
│   ├── results.json          # Pipeline output
│   └── traces/               # Per-account agent traces
├── docs/                      # Documentation
│   ├── README.md              # User documentation
│   └── schema/                # JSON schemas
│       └── mined.schema.json  # Output schema
├── scripts/                   # Build & run scripts
│   ├── build.sh               # Build scripts
│   ├── dev.sh                 # Development scripts
│   ├── format.sh              # Code formatting
│   ├── lint.sh                # Linting
│   ├── run_pipeline.sh        # Production pipeline runner
│   ├── test.sh                # Test runner
│   └── *.ps1                  # PowerShell equivalents
├── pyproject.toml             # Python project configuration
├── requirements.txt           # Dependencies
├── env.example                # Environment variables template
├── Dockerfile                 # Container configuration
└── README_PRODUCTION.md       # Production documentation
```

---

## 🔧 Function & Class Reference

### **Core Classes**

#### `HotelMinerPipeline`
**Location**: `run_pipeline.py`
**Purpose**: Main pipeline orchestrator

**Key Methods**:
- `async run()`: Execute complete pipeline
- `async _fetch_fresh_accounts()`: Get data from Atlanta API
- `async _initialize_components()`: Setup rate limiter, agent, processor
- `async _validate_first_accounts()`: Fail-fast validation
- `async _process_accounts()`: Batch process all accounts
- `async _write_results()`: Write results to file

#### `DataLoader`
**Location**: `data_loader.py`
**Purpose**: External data acquisition

**Key Methods**:
- `fetch_fresh_accounts()`: Get live data from Atlanta API
- `load_accounts_from_json()`: Load from JSON file (test compatibility)
- `load_accounts_from_csv()`: Load from CSV file (test compatibility)
- `_transform_api_data()`: Normalize Atlanta API response
- `_normalize_main_website()`: Clean and infer website domains

#### `SearchAgent`
**Location**: `search_agent.py`
**Purpose**: OpenAI API integration

**Key Methods**:
- `async fetch_account_data()`: Two-stage search for hotel data
- `async _search_with_year_constraint()`: Year-specific search
- `async _search_without_year_constraint()`: Agnostic search
- `_build_year_specific_prompt()`: Generate year-focused prompts
- `_build_prompt() (year-agnostic variant)`: Generate year-agnostic prompts

#### `HotelDataParser`
**Location**: `parser.py`
**Purpose**: Data validation and normalization

**Key Methods**:
- `parse_openai_response()`: Parse and validate OpenAI responses
- `_validate_hotels()`: Validate hotel data structure
- `_validate_price()`: Normalize price fields
- `check_year_mismatch()`: Validate year match accuracy
- `_calculate_completion_percentage()`: Calculate data completeness

#### `RateLimiter`
**Location**: `rate_limiter.py`
**Purpose**: Request rate management

**Key Methods**:
- `async __aenter__()`: Acquire rate limit slot
- `async execute_with_retry()`: Execute with retry logic
- `async get_stats()`: Get rate limiting statistics

#### `BatchProcessor`
**Location**: `rate_limiter.py`
**Purpose**: Batch processing orchestration

**Key Methods**:
- `async process_accounts()`: Process accounts in batches
- Progress callbacks and error handling

#### `OutputWriter`
**Location**: `output_writer.py`
**Purpose**: Result file management

**Key Methods**:
- `write_results()`: Atomic file writing
- `_prepare_output_data()`: Structure output with metadata
- `backup_existing_file()`: Create backups
- `clean_old_files()`: Manage backup rotation

### **Utility Functions**

#### `transform()` (miner.py)
**Purpose**: Transform raw ACVB records to standardized format
**Input**: Raw API records with mixed field names
**Output**: Normalized event dictionaries

#### `create_*()` Factory Functions
**Purpose**: Consistent component instantiation
**Locations**: Various modules
**Pattern**: `create_rate_limiter()`, `create_output_writer()`, etc.

---

## 🚨 Error Handling & Validation

### **Error Categories**

#### 1. **Data Source Errors**
- **Atlanta API Unavailable**: Network timeouts, auth failures
- **Empty Response**: No data in API response
- **Invalid JSON**: Malformed API response

#### 2. **OpenAI API Errors**
- **Rate Limit Exceeded**: 60 RPM limit hit
- **Authentication Failure**: Invalid API key
- **Timeout**: 60-second search timeout
- **Invalid Response**: Non-JSON response

#### 3. **Data Validation Errors**
- **Missing Required Fields**: AccountName, MeetingName, etc.
- **Invalid Data Types**: Wrong price format, invalid URLs
- **Schema Violations**: Data doesn't match expected structure

#### 4. **File I/O Errors**
- **Permission Denied**: Cannot write to output directory
- **Disk Full**: Insufficient storage space
- **Invalid File Paths**: Malformed output path

### **Error Recovery Strategies**

#### Fail-Fast Validation
```python
# Validate first 6 accounts immediately
await self._validate_first_accounts(accounts[:6], target_year)

# Fail if >50% validation errors
if failure_rate > 0.5:
    raise RuntimeError("Systematic data quality issue detected")
```

#### Graceful Degradation
```python
# Continue processing other accounts even if some fail
async def handle_batch_error(account: Dict[str, Any], error: Exception) -> Dict[str, Any]:
    return self.parser._create_empty_result(account, f"Processing error: {error}")
```

#### Retry Logic
```python
# Exponential backoff for rate limit errors
for attempt in range(self.config.retry_attempts):
    try:
        return await coro_func(*args, **kwargs)
    except RateLimitError:
        await asyncio.sleep(backoff_delay)
        backoff_delay *= self.config.backoff_multiplier
```

---

## ⚡ Performance, Rate Limiting, and Checkpoints

### **Rate Limiting Configuration**

#### OpenAI API Limits
```python
AGENT_MAX_CONCURRENT=3         # Max concurrent requests
AGENT_REQUESTS_PER_MINUTE=60   # Max requests per minute
AGENT_SEARCH_TIMEOUT=60        # Per-request timeout (seconds)
```

#### Batch Processing
```python
# Dynamic batch size calculation
base_batch = max(rpm_limit // 4, max_concurrent * 3, 5)
batch_size = min(base_batch, rpm_limit)
```

#### Request Distribution
```python
# Two-stage search: Stage 1 + Stage 2 per account
# 200 accounts × 2 searches = 400 total API calls
# At 60 RPM with 3 concurrent = ~6.6 minutes processing time
```

### **Performance Optimizations**

#### Async Concurrency
```python
# Process multiple accounts simultaneously
tasks = [process_account(account) for account in batch]
results = await asyncio.gather(*tasks, return_exceptions=True)
```

#### Memory Management
```python
# Process in batches to avoid memory spikes
for i in range(0, total_accounts, batch_size):
    batch = accounts[i:i + batch_size]
    # Process batch...
```

#### Caching
```python
# Website domain resolution caching
self._website_cache: Dict[str, str] = {}

# Rate limit tracking
self._request_times: list[float] = []
```

#### JSON Checkpoints
```python
# As we build the full JSON dataframe save each {AccountName} JSON result in results/AccountName in unique JSON file
# At the start of each run we need to check this folder to ALWAYS sort our run order from oldest data to newest data
# If an AccountName has been added to our JSON dataframe that did not previously exist these should be first in our run order
```
---

## 📋 Operational Procedures

### **Standard Pipeline Execution**

#### 1. **Test Run**
```bash
cd /Users/pluto/Event_Hotels/Hotel_Miner
python -m src.hotelmine.app --max-accounts 5 --output results/test.json
```

#### 2. **Production Run**
```bash
cd /Users/pluto/Event_Hotels/Hotel_Miner
python -m src.hotelmine.app --output results/results.json
```

#### 3. **Debug Run**
```bash
cd /Users/pluto/Event_Hotels/Hotel_Miner
python -m src.hotelmine.app --debug --year 2026 --max-accounts 10 --output results/debug.json
```

#### 4. **Streaming Output**
```bash
cd /Users/pluto/Event_Hotels/Hotel_Miner
python -m src.hotelmine.app --streaming --year 2025 --output results/streaming.json
```

CLI Behavior:
- `--year` is optional. Omit it to process all years present in the dataset; the agent still performs year-specific searches using each account’s inferred `target_year`.

### **Environment Setup**

#### 1. **Install Dependencies**
```bash
pip install -r requirements.txt
```

#### 2. **Configure Environment**
```bash
cp env.example .env.local
# Edit .env.local with your API keys and settings
```

#### 3. **Set Required Variables**
```bash
export OPENAI_API_KEY="your-openai-api-key-here"
```

#### 4. **Validate Configuration**
```bash
python -c "from src.hotelmine.config import get_all_settings, validate_agent_settings; settings, agent_settings, validation_settings = get_all_settings(); errors = validate_agent_settings(agent_settings); print('Configuration valid' if not errors else f'Errors: {errors}')"
```

### **Output Verification**

#### 1. **Check Results**
```bash
head -c 500 results/results.json  # View first 500 chars
```

#### 2. **Validate Schema**
```bash
python -c "import json; from jsonschema import validate; schema = json.load(open('docs/schema/mined.schema.json')); data = json.load(open('results/results.json')); validate(data, schema); print('Schema validation passed')"
```

#### 3. **Inspect Traces**
```bash
Get-ChildItem results/traces | Select-Object -First 5
```

#### 4. **Generate Summary**
```bash
python -c "
import json
with open('results/results.json') as f:
    data = json.load(f)
meta = data['metadata']
print(f'Total: {meta[\"total_accounts\"]}, Success: {meta[\"successful_accounts\"]}, Failed: {meta[\"failed_accounts\"]}, Completion: {meta[\"average_completion_percentage\"]}%')
"
```

---

## 🔐 Security & Best Practices

### **API Key Management**

#### 1. **OpenAI API Key**
```bash
# Set securely in environment
export OPENAI_API_KEY="sk-your-key-here"

# Never commit API keys
# Use .env.local (ignored by git)
# Rotate keys regularly
```

#### 2. **Atlanta API Authentication**
```python
# Hardcoded auth value in AGENTS.md
authval = "@ACVBINTERNAL209383"  # Internal use only
```

### **Data Handling**

#### 1. **No Synthetic Data**
```python
# ❌ NEVER generate synthetic data
# ✅ ALWAYS use real web search results
raise ValueError("Cannot process synthetic data")
```

#### 2. **Real Web Search Only**
```python
# ✅ Use OpenAI's web_search tool
tools=[{"type": "web_search"}]

# ❌ Never use local scraping
# ❌ Never use memory-based data
```

### **Code Quality**

#### 1. **Type Hints**
```python
from typing import Dict, List, Any, Optional, Union
def process_data(data: Dict[str, Any]) -> List[Dict[str, Any]]:
```

#### 2. **Error Handling**
```python
try:
    result = await api_call()
except Exception as e:
    log.error(f"API call failed: {e}")
    raise
```

#### 3. **Logging**
```python
log.info(f"Processing {len(accounts)} accounts")
log.warning(f"Year mismatch for {account_name}")
log.error(f"Failed to process {account_name}: {error}")
```

---

## 🔧 Troubleshooting

### **Common Issues**

#### 1. **Atlanta API Unavailable**
```
ERROR: Failed to fetch data from API: URLError
```
**Solution**: Check network connectivity, API status, retry with backoff

#### 2. **OpenAI Rate Limit**
```
ERROR: Rate limit error on attempt 1, retrying in 5s
```
**Solution**: Wait for rate limit reset, reduce concurrent requests if needed

#### 3. **Empty Output File**
```
WARNING: No results to write
```
**Solution**: Check Atlanta API response, verify OpenAI API key, check logs for errors

#### 4. **Schema Validation Errors**
```
ERROR: Schema validation failed
```
**Solution**: Check data structure matches expected format, review parser logs

### **Debug Mode**

#### 1. **Enable Debug Logging**
```bash
python run_pipeline.py --debug --max-accounts 5
```

#### 2. **Check Configuration**
```bash
python -c "from src.hotelmine.config import get_all_settings; print(get_all_settings())"
```

#### 3. **Test Individual Components**
```python
from src.hotelmine.data_loader import DataLoader
loader = DataLoader()
accounts = await loader.fetch_fresh_accounts(2025)
print(f"Fetched {len(accounts)} accounts")
```

### **Performance Monitoring**

#### 1. **Processing Rate**
```bash
# Monitor accounts per minute
# Expected: ~30-40 accounts/minute with current limits
```

#### 2. **Success Rate**
```bash
# Monitor completion percentage
# Target: >85% hotel data completion
```

#### 3. **Error Rates**
```bash
# Monitor failure rates
# Target: <15% account processing failures
```

---

## 📈 Future Enhancements

### **Immediate Priorities**
- [ ] Add Atlanta API health monitoring
- [ ] Add detailed performance metrics
- [ ] Enhance error reporting with stack traces
- [ ] Add real-time dashboard for monitoring
- [ ] Add data quality scoring algorithms
- [ ] Automated pipeline scheduling and orchestration

---

## 📞 Support & Maintenance

### **Development Team**
- **Primary Contact**: [Your Name/Team]
- **Repository**: `/Users/pluto/Event_Hotels/Hotel_Miner`
- **Documentation**: `README_PRODUCTION.md`, `README_v2.md`

### **Key Files for Maintenance**
- `src/hotelmine/config.py`: Configuration changes
- `src/hotelmine/data_loader.py`: Atlanta API integration
- `src/hotelmine/search_agent.py`: OpenAI API integration
- `AGENTS.md`: This system architecture document

### **Critical Dependencies**
- **OpenAI API**: Primary data enrichment service
- **Atlanta CVB API**: Primary data source
- **Python 3.9+**: Runtime environment
- **AsyncIO**: Core concurrency framework

---

**Last Updated**: 2025-01-21
**Version**: v2.0.0
**Status**: Production Ready ✅
