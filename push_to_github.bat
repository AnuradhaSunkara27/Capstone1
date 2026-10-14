@echo off
echo ==================================================================
echo  Pushing Distributed RAG Pipeline to GitHub...
echo  Target: https://github.com/AnuradhaSunkara27/capstone1
echo ==================================================================

git branch -M main
git remote set-url origin https://github.com/AnuradhaSunkara27/capstone1.git
git push -u origin main

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [SUCCESS] Successfully pushed all code to https://github.com/AnuradhaSunkara27/capstone1!
) else (
    echo.
    echo [NOTICE] If prompted for credentials, sign in via browser or use a GitHub Personal Access Token:
    echo   git push -u https://^<YOUR_TOKEN^>@github.com/AnuradhaSunkara27/capstone1.git main
)
pause
