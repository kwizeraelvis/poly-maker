"""
DISABLED: Old market making functionality
This module has been replaced by the expiration strategy in expiration_strategy.py
"""
import asyncio

async def perform_trade(market):
    """
    Old market making function - now disabled.
    The expiration strategy handles all trading activities.
    """
    # This function is now disabled since we're using the expiration strategy
    pass

def send_buy_order(order):
    """Disabled - use expiration strategy instead"""
    pass

def send_sell_order(order):
    """Disabled - use expiration strategy instead"""
    pass

# Dictionary to store locks for each market to prevent concurrent trading on the same market
market_locks = {}