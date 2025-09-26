param(
    [Parameter(Mandatory = True)][int],
    [int],
    [string] = "results/results.json"
)

 = @('--year', , '--output', )
if (System.Management.Automation.PSBoundParametersDictionary.ContainsKey('MaxAccounts')) {
     += @('--max-accounts', )
}

python -m src.hotelmine.app @arguments