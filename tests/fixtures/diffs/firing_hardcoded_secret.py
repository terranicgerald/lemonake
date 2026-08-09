STRIPE_KEY = "sk-live-4eC39HqLyjWDarjtT1zdp7dc"


def charge(amount):
    stripe.api_key = STRIPE_KEY
    return stripe.Charge.create(amount=amount, currency="usd")
