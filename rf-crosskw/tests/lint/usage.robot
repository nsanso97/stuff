*** Settings ***
Library     FormLibrary


*** Test Cases ***
Good Calls
    Select 'red' in field 'Color'    force=${True}    index=1
    Type 'x' in row 3    0.5    column=A
    Click in field 'OK'    shift=${True}
    FormLibrary.Click in row 2
    Get Calls

Bad Calls
    Select 'red' in row 1
    Click in row abc
    Get Calls    unexpected
