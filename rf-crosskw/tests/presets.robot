*** Settings ***
Documentation       Keywords built with functools.partial (in __init__) and partialmethod (class level).
Library             MouseLib


*** Test Cases ***
Partial Presets A Default
    Click on button 'OK'
    Right Click on button 'OK'    count=3
    Calls Should Be
    ...    click(Button(label='OK'), button='left', count=1, modifiers='')
    ...    click(Button(label='OK'), button='right', count=3, modifiers='')

Remaining Arguments Still Work
    Double Click on button 'OK'    modifiers=shift
    Calls Should Be
    ...    click(Button(label='OK'), button='left', count=2, modifiers='shift')

Preset Required Positional Makes The Rest Named Only
    Press Enter on button 'OK'    times=2
    Calls Should Be
    ...    press(Button(label='OK'), key='ENTER', times=2, delay=0.0)

Rest Is Not Positional Anymore
    Run Keyword And Expect Error    *expected 0 non-named arguments, got 1.
    ...    Press Enter on button 'OK'    2

Partialmethod Binds Like A Method
    Log Info on button 'OK'    message=hello
    Log Warning on page 'Home'
    Calls Should Be
    ...    log(Button(label='OK'), level='INFO', message='hello')
    ...    log(Page(title='Home'), level='WARN', message='')

Groups Still Apply
    Run Keyword And Expect Error    No keyword with name 'Click on page 'Home'' found.*
    ...    Click on page 'Home'


*** Keywords ***
Calls Should Be
    [Arguments]    @{expected}
    ${calls} =    Get Calls
    Should Be Equal    ${calls}    ${expected}
