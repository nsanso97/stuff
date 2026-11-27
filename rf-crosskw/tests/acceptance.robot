*** Settings ***
Documentation       Each test checks the exact calls the action/target functions received.
Library             FormLibrary    prefix=>


*** Variables ***
${COLOR}    blue


*** Test Cases ***
Embedded Only
    ${ret} =    Select 'red' in field 'Color'
    Should Be Equal    ${ret}    red
    Calls Should Be
    ...    >in_field('Color', index=0)
    ...    >select_color(Field(name='Color', index=0), 'red', force=False)

Embedded From Variables
    Select '${COLOR}' in field 'Paint ${COLOR}'
    Calls Should Be
    ...    >in_field('Paint blue', index=0)
    ...    >select_color(Field(name='Paint blue', index=0), 'blue', force=False)

Named Args To Both Sides With Conversion
    Select 'red' in field 'Color'    force=yes    index=2
    Calls Should Be
    ...    >in_field('Color', index=2)
    ...    >select_color(Field(name='Color', index=2), 'red', force=True)

Positional Args Split Between Action And Target
    Type 'hi' in field 'Name'    0.5    3    TAB    ENTER
    Calls Should Be
    ...    >in_field('Name', index=3)
    ...    >type_text(Field(name='Name', index=3), 'hi', delay=0.5, keys=('TAB', 'ENTER'))

Positional And Named Mixed
    Type 'hi' in field 'Name'    0.25    index=1
    Calls Should Be
    ...    >in_field('Name', index=1)
    ...    >type_text(Field(name='Name', index=1), 'hi', delay=0.25, keys=())

Embedded Value That Looks Like Named Arg
    Type 'a=b' in field 'x=y'
    Calls Should Be
    ...    >in_field('x=y', index=0)
    ...    >type_text(Field(name='x=y', index=0), 'a=b', delay=0.0, keys=())

Custom Regexp Embedded Arg And Positional Only Target
    Click in row 7    right    column=Price
    Calls Should Be
    ...    >in_row(7, column='Price')
    ...    >click(Cell(row=7, column='Price'), button='right', modifiers={})

Free Named Args
    Click in field 'OK'    shift=true    ctrl=false
    Calls Should Be
    ...    >in_field('OK', index=0)
    ...    >click(Field(name='OK', index=0), button='left', modifiers={'shift': True, 'ctrl': False})

Incompatible Pair Is Not Generated
    Run Keyword And Expect Error    No keyword with name 'Select 'red' in row 1' found.*
    ...    Select 'red' in row 1

Custom Regexp Rejects Non Matching
    Run Keyword And Expect Error    No keyword with name 'Click in row abc' found.*
    ...    Click in row abc

Wrong Argument Count Is Reported By Robot
    Run Keyword And Expect Error
    ...    Keyword 'FormLibrary.Select '\${color}' In Field '\${field}'' expected 0 to 1 non-named arguments, got 2.
    ...    Select 'red' in field 'x'    1    2

Positional Then Same Named Behaves Like Static Keywords
    Run Keyword And Expect Error
    ...    Keyword 'FormLibrary.Select '\${color}' In Field '\${field}'' expected 0 to 1 non-named arguments, got 2.
    ...    Select 'red' in field 'x'    1    index=2

Bad Type Is Reported By Robot
    Run Keyword And Expect Error
    ...    ValueError: Argument 'index' got value 'abc' that cannot be converted to integer.
    ...    Select 'red' in field 'x'    index=abc

Full Library Name Works
    FormLibrary.Click in field 'A'
    Calls Should Be
    ...    >in_field('A', index=0)
    ...    >click(Field(name='A', index=0), button='left', modifiers={})


*** Keywords ***
Calls Should Be
    [Arguments]    @{expected}
    ${calls} =    Get Calls
    Should Be Equal    ${calls}    ${expected}
