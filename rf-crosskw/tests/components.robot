*** Settings ***
Documentation       Components: import args reach __init__, all parts share one flat pool,
...                 pairs are blocked by groups only.
Library             WebLib    https://example.com    timeout=2.5
Library             NestedLib


*** Test Cases ***
Action And Target From Same Component
    WebLib.Fill 'hello' in input 'Name'    clear=no
    Calls Should Be
    ...    https://example.com|2.5|in_input('Name')
    ...    https://example.com|2.5|fill(Input(label='Name'), 'hello', clear=False)

Action From One Component With Target From Another
    ${text} =    WebLib.Read in input 'Name'    yes
    Should Be Equal    ${text}    text of Input(label='Name')
    Calls Should Be
    ...    https://example.com|2.5|in_input('Name')
    ...    https://example.com|2.5|read(Input(label='Name'), strip=True)

Type Filter Applies Across Components
    Run Keyword And Expect Error    No keyword with name 'WebLib.Fill 'x' in row 1' found.*
    ...    WebLib.Fill 'x' in row 1

Plain Keyword From Component
    ${n} =    WebLib.Row Count
    Should Be Equal    ${n}    ${3}

Same Group Pairs
    WebLib.Delete for user 7
    WebLib.Refund for order 9
    Calls Should Be
    ...    https://example.com|2.5|for_user(7)
    ...    https://example.com|2.5|delete(7)
    ...    https://example.com|2.5|for_order(9)
    ...    https://example.com|2.5|refund(9)

Action In Several Groups Pairs With Each
    WebLib.Audit for user 1
    WebLib.Audit for order 2
    Calls Should Be
    ...    https://example.com|2.5|for_user(1)
    ...    https://example.com|2.5|audit(1)
    ...    https://example.com|2.5|for_order(2)
    ...    https://example.com|2.5|audit(2)

Different Groups Are Blocked
    Run Keyword And Expect Error    No keyword with name 'WebLib.Delete for order 1' found.*
    ...    WebLib.Delete for order 1
    Run Keyword And Expect Error    No keyword with name 'WebLib.Refund for user 1' found.*
    ...    WebLib.Refund for user 1

Nested Component Keywords Run
    NestedLib.Fill 'a' in input 'Name'
    ${text} =    NestedLib.Read in row 2
    Should Be Equal    ${text}    text of Row(number=2)
    ${calls} =    NestedLib.Get Calls
    Should Be Equal    ${calls}    ${{["in_input('Name')", "fill(Input(label='Name'), 'a', clear=True)", "in_row(2)", "read(Row(number=2), strip=False)"]}}

Nested Parts Pair With Each Other Like Siblings
    ${text} =    NestedLib.Read in input 'Name'
    Should Be Equal    ${text}    text of Input(label='Name')

Root Target Pairs With Nested Actions
    NestedLib.Fill 'b' in dialog 'Login'    clear=${False}
    ${calls} =    NestedLib.Get Calls
    Should Be Equal    ${calls}    ${{["in_dialog('Login')", "fill(Input(label='dialog:Login'), 'b', clear=False)"]}}


*** Keywords ***
Calls Should Be
    [Arguments]    @{expected}
    ${calls} =    WebLib.Get Calls
    Should Be Equal    ${calls}    ${expected}
