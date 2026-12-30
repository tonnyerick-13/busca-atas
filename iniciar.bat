@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

REM Caminho rapido: se .venv e o hash de requirements.txt estiverem prontos, abre direto
if exist ".\.venv\Scripts\python.exe" if exist ".\.venv\Scripts\streamlit.exe" (
    ".\.venv\Scripts\python.exe" "scripts\setup_inicial.py" --verificar >nul 2>&1
    if not errorlevel 1 goto iniciar_app
)

REM Procura Python 3.11+ real (ignora o atalho da Microsoft Store)
set "PY_CMD="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"

if not defined PY_CMD (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD goto sem_python
goto executar_setup

:sem_python
echo ================================================================
echo   Busca Atas - Python 3.11+ nao encontrado
echo ================================================================
echo Para executar o Busca Atas localmente, e necessario ter o
echo Python 3.11 ou superior instalado neste computador.
echo.
where winget >nul 2>&1
if errorlevel 1 goto sem_python_manual
choice /c SN /n /m "Deseja instalar o Python 3.12 automaticamente via winget agora? [S/N]: "
if errorlevel 2 goto sem_python_manual
echo.
echo Instalando Python 3.12 (escopo de usuario)...
winget install -e --id Python.Python.3.12 --scope user
if errorlevel 1 (
    echo.
    echo [AVISO] Nao foi possivel concluir a instalacao via winget.
    goto sem_python_manual
)
echo.
echo [OK] Python instalado! Feche esta janela e de clique duplo
echo novamente em iniciar.bat para concluir a configuracao inicial.
pause
exit /b 0

:sem_python_manual
echo.
echo Baixe e instale manualmente em:
echo   https://www.python.org/downloads/
echo Importante: na instalacao, marque a opcao "Add Python to PATH".
echo Depois, abra novamente o arquivo iniciar.bat.
echo.
pause
exit /b 1

:executar_setup
%PY_CMD% "scripts\setup_inicial.py"
set "SETUP_RC=%ERRORLEVEL%"
if "%SETUP_RC%"=="2" (
    echo.
    pause
    exit /b 0
)
if not "%SETUP_RC%"=="0" (
    echo.
    echo [ERRO] A configuracao inicial nao foi concluida.
    pause
    exit /b 1
)

:iniciar_app
echo.
echo Iniciando o Busca Atas... (feche esta janela ou pressione Ctrl+C para encerrar)
echo.
".\.venv\Scripts\streamlit.exe" run app.py --server.address 127.0.0.1
if errorlevel 1 (
    echo.
    echo [ERRO] O Busca Atas foi encerrado com erro.
    pause
    exit /b 1
)
exit /b 0
