*** Settings ***
Library     WebLib    https://example.com
Library     NestedLib


*** Test Cases ***
Good
    WebLib.Read in input 'Name'    strip=${True}
    WebLib.Delete for user 3
    NestedLib.Read in input 'Name'
    WebLib.Row Count

Bad
    WebLib.Delete for order 3
    WebLib.Row Count    extra
    NestedLib.Fill 'x' in row 1
