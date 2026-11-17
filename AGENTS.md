# Project Rules: HWiNFO64 CSV to ZIP Converter
1. NEVER read raw HWiNFO64 .csv files into LLM context. Use synthetic test data or inspect only column names via short Python scripts.
2. Keep strict 4-file modularity:
   - parser_engine.py (CSV sanitization, stats .txt generation, sensor grouping)
   - graph_renderer.py (Headless Matplotlib Agg grouped JPEG rendering to memory)
   - batch_worker.py (QThread queue processor, fault isolation, in-memory/temp ZIP builder)
   - app_ui.py (Minimalist PySide6 GUI, 3-slot conveyor animation, Save As dialog)
3. Modify ONLY the file requested in the current step. Keep code clean, typed, and dependency-light.

4. Environment is Windows PowerShell. NEVER use bash heredocs (<< 'EOF'). Edit files using native file tools and run tests via .\.venv\Scripts\python.exe without leaving scratch files behind.
