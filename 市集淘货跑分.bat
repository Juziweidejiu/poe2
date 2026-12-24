@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "BUILD=%~1"
if defined BUILD set "BUILD=%BUILD:"=%"

if "%BUILD%"=="" (
    set "DEFAULT_BUILD="
    if exist "角色信息.txt" (
        set "DEFAULT_BUILD=角色信息.txt"
    ) else if exist "build.xml" (
        set "DEFAULT_BUILD=build.xml"
    )

    if defined DEFAULT_BUILD (
        echo 检测到默认角色文件: %DEFAULT_BUILD%
        set /p "BUILD=请输入或拖入角色 PoB 文件路径 (.txt/.xml) [直接回车使用默认]: "
        if not defined BUILD set "BUILD=%DEFAULT_BUILD%"
    ) else (
        set /p "BUILD=请输入或拖入角色 PoB 文件路径 (.txt/.xml) 或分享码: "
    )
)

if defined BUILD set "BUILD=%BUILD:"=%"
if "%BUILD%"=="" (
    echo [错误] 未提供角色文件或分享码。
    pause
    exit /b 1
)

echo.
echo 请选择要淘货的装备槽位:
echo   1. boots   (鞋子)
echo   2. gloves  (手套)
echo   3. ring    (戒指)
echo   4. amulet  (项链)
echo   5. helmet  (头盔)
echo   6. body    (胸甲)
echo   7. belt    (腰带)
echo   8. weapon  (武器)
set "PRESET_INPUT="
set /p "PRESET_INPUT=请输入序号或名称 (默认 boots): "
if not defined PRESET_INPUT set "PRESET_INPUT=boots"
set "PRESET_INPUT=%PRESET_INPUT: =%"

set "PRESET=%PRESET_INPUT%"
if "%PRESET_INPUT%"=="1" set "PRESET=boots"
if "%PRESET_INPUT%"=="2" set "PRESET=gloves"
if "%PRESET_INPUT%"=="3" set "PRESET=ring"
if "%PRESET_INPUT%"=="4" set "PRESET=amulet"
if "%PRESET_INPUT%"=="5" set "PRESET=helmet"
if "%PRESET_INPUT%"=="6" set "PRESET=body"
if "%PRESET_INPUT%"=="7" set "PRESET=belt"
if "%PRESET_INPUT%"=="8" set "PRESET=weapon"

set "MAXDIV="
set /p "MAXDIV=请输入最高预算 (神圣石 D，默认 10): "
if not defined MAXDIV set "MAXDIV=10"
set "MAXDIV=%MAXDIV: =%"

set "LIMIT="
set /p "LIMIT=请输入拉取挂单数量 (默认 10): "
if not defined LIMIT set "LIMIT=10"
set "LIMIT=%LIMIT: =%"

echo.
echo 正在运行: python "%~dp0tools\shop_ranker.py" "%BUILD%" --preset %PRESET% --max-div %MAXDIV% --limit %LIMIT%
echo.
python "%~dp0tools\shop_ranker.py" "%BUILD%" --preset %PRESET% --max-div %MAXDIV% --limit %LIMIT%
echo.
pause
endlocal
