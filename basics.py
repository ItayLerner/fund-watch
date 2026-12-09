# 1. Variables: a name that points to a value
company = "Navitas Petroleum"   # text is called a string
stake_percent = 8.3              # a number
is_israeli = True                # True or False is called a boolean

# 2. f-strings: put variables inside text with {curly braces}
print(f"The fund holds {stake_percent}% of {company}")

# 3. Lists: an ordered collection, in square brackets
holdings = ["Navitas", "Shufersal", "Nova"]
print(holdings[0])        # the first item (counting starts at 0)
print(len(holdings))      # how many items
holdings.append("Camtek") # add one

# 4. Dictionaries: labelled values, in curly braces
nova = {"name": "Nova", "sector": "Semiconductors", "listed_on": ["NASDAQ", "TASE"]}
print(nova["sector"])

# 5. Loops and if: do something for each item, sometimes only when a condition holds
for name in holdings:
    if name.startswith("N"):
        print(name, "starts with N")

# 6. Functions: a reusable recipe with a name
def headline(name, change):
    direction = "up" if change > 0 else "down"
    return f"{name} is {direction} {abs(change)}% today"

print(headline("Shufersal", -2.2))