@echo off
REM Trust the self-signed certificate for https://47.111.206.237 (current user, no admin needed)
set "CERT=%~dp0certs\plant-atlas.crt"
if not exist "%CERT%" (
  echo Certificate not found: %CERT%
  pause
  exit /b 1
)
certutil -user -addstore -f Root "%CERT%"
if errorlevel 1 (
  echo Failed to import certificate.
  pause
  exit /b 1
)
echo.
echo Done. Open https://47.111.206.237 in Edge/Chrome to verify the lock icon.
pause
