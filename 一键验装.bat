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
echo 当前角色配置: %BUILD%

:LOOP
echo.
echo ============================================================
echo 在游戏内或市集按 Ctrl+C 复制装备后按回车 (输入 q 回车退出)
echo ============================================================
set "CHOICE="
set /p "CHOICE=按回车开始验装 > "
if defined CHOICE set "CHOICE=%CHOICE: =%"
if /i "%CHOICE%"=="q" goto END

python "%~dp0tools\eval_item.py" "%BUILD%" --clipboard
goto LOOP

:END
endlocal
