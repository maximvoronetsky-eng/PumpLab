# PumpLab Portable — notices

The offline compatibility adapter in this directory replaces the hosted UI SDK. It reuses the project's original React UI, notebook action sources, engineering modules and JSON resources. No Co-scientist server client or account credentials are shipped by this build.

The runtime/build uses third-party software, including Python, NumPy, SciPy, pandas, matplotlib, Pillow, openpyxl, fluids, PyInstaller, React, React DOM, react-plotly.js, Plotly.js, lucide-react, SheetJS (xlsx) and esbuild. Their respective licences and notices apply. Python and numerical package notices are carried with their installed distributions as collected by PyInstaller. The frontend build retains esbuild legal-comment notices beside the bundle. Review the complete generated distribution and third-party licence obligations before redistribution; this document is not a substitute for those licences or a legal review. No new licence grant is made for the existing PumpLab project by this adapter.

No proprietary ANSI/HI publication, uploads directory, prior session state or user export directory is intentionally included in the runtime payload. Versioned application reference and engineering benchmark data remain included; keep the source and build artefacts private if those data are confidential. References, formula identifiers and audit conclusions do not reproduce the complete standard or certify compliance with it.

The Windows executable is unsigned unless the distributor signs it separately. A source build kit is not a prebuilt Windows executable. Linux tests do not constitute Windows execution tests.
