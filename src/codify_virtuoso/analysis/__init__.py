"""Shared analysis of raw simulation data, read where Cadence, Spectre or EMX wrote it.

`readers` turns raw files into arrays with their identity checked, `network` computes on general N-port networks,
`substitute` turns a substitution question into a standard deck-experiment cases file. Nothing here decides what a
result means; the analyst chooses what to compute and states how.
"""
