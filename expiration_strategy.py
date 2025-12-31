"""
Expiration-based trading strategy for Polymarket
Implements the "split and merge" approach for short-term Bitcoin markets
"""
import gc
import time
import asyncio
import traceback
import pandas as pd
import math
from datetime import datetime, timedelta

import poly_data.global_state as global_state
import poly_data.CONSTANTS as CONSTANTS

from poly_data.trading_utils import get_best_bid_ask_deets, get_order_prices, get_buy_sell_amount, round_down, round_up
from poly_data.data_utils import get_position, get_order, set_position


def filter_bitcoin_markets(df):
    """
    Filter markets to only include short-term Bitcoin up/down markets with 15-minute windows
    """
    # Filter for Bitcoin-related markets
    bitcoin_keywords = ['bitcoin', 'btc', 'Bitcoin', 'BTC']
    bitcoin_mask = df['question'].str.contains('|'.join(bitcoin_keywords), case=False)
    
    # Look for markets that are likely short-term by checking for time-related keywords
    time_keywords = ['minute', 'min', 'hour', 'hr', 'second', 'sec', '15-', '30-', '60-']
    time_mask = df['question'].str.contains('|'.join(time_keywords), case=False, na=False)
    
    # Additional criteria: look for markets that have short timeframes
    # These are typically markets with time-based outcomes
    short_term_mask = time_mask
    
    # Combine filters
    result_df = df[bitcoin_mask & short_term_mask].copy()
    
    # If no short-term markets found, just return Bitcoin markets
    if len(result_df) == 0:
        result_df = df[bitcoin_mask].copy()
    
    # Sort by time to expiration to prioritize markets that are expiring soon
    result_df = result_df.sort_values('end_date_iso', ascending=True)
    
    return result_df


def identify_best_markets_for_expiration_strategy(df):
    """
    Identify the best markets for the expiration strategy based on multiple criteria:
    - Time to expiration
    - Market liquidity (spread)
    - Trading volume potential
    """
    # Filter for Bitcoin markets first
    bitcoin_markets = filter_bitcoin_markets(df)
    
    if len(bitcoin_markets) == 0:
        return df  # Return all markets if no Bitcoin markets found
    
    # Calculate time to expiration for each market
    markets_with_time = []
    for _, market in bitcoin_markets.iterrows():
        time_to_exp = calculate_expiration_time(market)
        market_copy = market.copy()
        market_copy['time_to_expiration_minutes'] = time_to_exp.total_seconds() / 60
        markets_with_time.append(market_copy)
    
    # Convert back to DataFrame
    result_df = pd.DataFrame(markets_with_time)
    
    # Filter for markets expiring in the next 15 minutes
    result_df = result_df[result_df['time_to_expiration_minutes'] <= 15]
    
    # Further filter for markets with good liquidity (low spread)
    result_df = result_df[result_df['spread'] <= 0.15]  # Keep markets with spread <= 15 cents
    
    # Sort by time to expiration (closest first)
    result_df = result_df.sort_values('time_to_expiration_minutes', ascending=True)
    
    return result_df


def calculate_expiration_time(market_row):
    """
    Calculate the time until market expiration
    """
    try:
        # Parse the end date from the market data
        end_date_str = market_row.get('end_date_iso', '')
        if end_date_str:
            end_time = pd.to_datetime(end_date_str)
            current_time = pd.Timestamp.utcnow().tz_localize(None)
            time_to_expiration = end_time - current_time
            return time_to_expiration
        else:
            # If no end date is available, return a large timedelta
            return timedelta(days=30)  # Default to 30 days if no expiration date
    except Exception as e:
        print(f"Error calculating expiration time: {e}")
        return timedelta(days=30)


def should_trade_market(market_row):
    """
    Determine if we should trade this market based on expiration time
    """
    time_to_expiration = calculate_expiration_time(market_row)
    
    # Only trade markets that are expiring within 15 minutes to 2 minutes
    # This gives us time to set up positions and prepare for expiration
    if timedelta(minutes=2) <= time_to_expiration <= timedelta(minutes=15):
        return True
    return False


def should_merge_position(position1, position2, market_row):
    """
    Determine if we should merge positions based on market clarity near expiration
    """
    time_to_expiration = calculate_expiration_time(market_row)
    
    # Only check for merging if we're within 2 minutes of expiration
    if time_to_expiration <= timedelta(minutes=2):
        # Get current market prices to assess clarity
        try:
            deets1 = get_best_bid_ask_deets(market_row['condition_id'], 'token1', 100, 0.1)
            deets2 = get_best_bid_ask_deets(market_row['condition_id'], 'token2', 100, 0.1)
            
            best_bid1 = deets1.get('best_bid', 0.5)  # Price for YES tokens
            best_ask1 = deets1.get('best_ask', 0.5)  # Price for YES tokens
            best_bid2 = deets2.get('best_bid', 0.5)  # Price for NO tokens
            best_ask2 = deets2.get('best_ask', 0.5)  # Price for NO tokens
            
            # Calculate midpoint prices for both outcomes
            mid_price1 = (best_bid1 + best_ask1) / 2  # YES token price
            mid_price2 = (best_bid2 + best_ask2) / 2  # NO token price
            
            # The sum of both prices should be ~1.0 (one will win, other will lose)
            # If one is clearly winning, its price will be high and the other low
            total_price = mid_price1 + mid_price2
            
            # Check if one side is clearly winning (price near 1.0 while other is near 0)
            # Thresholds: if YES > 0.9 and NO < 0.1, or YES < 0.1 and NO > 0.9
            if (mid_price1 > 0.9 and mid_price2 < 0.1) or (mid_price1 < 0.1 and mid_price2 > 0.9):
                print(f"Market clarity detected: YES={mid_price1:.2f}, NO={mid_price2:.2f}. Merging positions.")
                return True
            elif 0.4 <= mid_price1 <= 0.6 and 0.4 <= mid_price2 <= 0.6:
                # If both prices are around 0.5, it's unclear - wait for expiration
                print(f"Market clarity unclear (YES={mid_price1:.2f}, NO={mid_price2:.2f}), waiting for clearer outcome")
                return False
            else:
                # Some level of clarity but not definitive - check if close to expiration
                if time_to_expiration <= timedelta(minutes=1):
                    # If very close to expiration and there's some clarity, merge
                    print(f"Near expiration with some clarity: YES={mid_price1:.2f}, NO={mid_price2:.2f}. Merging positions.")
                    return True
                else:
                    # Not quite clear enough yet, wait
                    print(f"Some market movement detected but not clear: YES={mid_price1:.2f}, NO={mid_price2:.2f}. Waiting...")
                    return False
        except Exception as e:
            print(f"Error assessing market clarity: {e}")
            return False
    
    return False


def create_neutral_position(market_row, total_usdc_amount):
    """
    Create a neutral position by splitting USDC equally into YES and NO positions
    """
    client = global_state.client
    
    # Get token details
    token1 = int(market_row['token1'])
    token2 = int(market_row['token2'])
    
    # Calculate amount to spend on each side (half of total)
    usdc_per_side = total_usdc_amount / 2
    
    # Get current market prices
    deets1 = get_best_bid_ask_deets(market_row['condition_id'], 'token1', 100, 0.1)
    deets2 = get_best_bid_ask_deets(market_row['condition_id'], 'token2', 100, 0.1)
    
    # Get best prices for buying
    best_ask1 = deets1.get('best_ask', 0.5)  # Price to buy YES tokens
    best_ask2 = deets2.get('best_ask', 0.5)  # Price to buy NO tokens
    
    # Calculate quantities to buy with available USDC
    qty1 = usdc_per_side / best_ask1 if best_ask1 > 0 else 0
    qty2 = usdc_per_side / best_ask2 if best_ask2 > 0 else 0
    
    # Ensure we don't exceed available balances
    current_usdc = client.get_usdc_balance()
    if current_usdc < total_usdc_amount:
        print(f"Not enough USDC: need {total_usdc_amount}, have {current_usdc}")
        return False
    
    # Place orders for both sides to create neutral position
    success = True
    
    if qty1 > 0 and best_ask1 > 0:
        print(f"Creating YES position: {qty1:.2f} tokens at {best_ask1:.4f} each")
        try:
            client.create_order(token1, 'BUY', best_ask1, qty1, market_row['neg_risk'] == 'TRUE')
        except Exception as e:
            print(f"Error creating YES position: {e}")
            success = False
    
    if qty2 > 0 and best_ask2 > 0:
        print(f"Creating NO position: {qty2:.2f} tokens at {best_ask2:.4f} each")
        try:
            client.create_order(token2, 'BUY', best_ask2, qty2, market_row['neg_risk'] == 'TRUE')
        except Exception as e:
            print(f"Error creating NO position: {e}")
            success = False
    
    return success


def handle_expired_markets():
    """
    Check for markets that have expired and handle collection of winnings
    """
    if global_state.df is None:
        return
    
    current_time = pd.Timestamp.utcnow().tz_localize(None)
    
    # Find markets that have expired but we might still have positions in
    for _, market_row in global_state.df.iterrows():
        try:
            end_date_str = market_row.get('end_date_iso', '')
            if end_date_str:
                end_time = pd.to_datetime(end_date_str)
                
                # Check if market has expired (more than 1 minute ago to be sure)
                if current_time > end_time + timedelta(minutes=1):
                    token1 = int(market_row['token1'])
                    token2 = int(market_row['token2'])
                    
                    pos_1 = get_position(token1)['size']
                    pos_2 = get_position(token2)['size']
                    
                    if pos_1 > CONSTANTS.MIN_MERGE_SIZE or pos_2 > CONSTANTS.MIN_MERGE_SIZE:
                        print(f"Found expired market with remaining positions: {market_row['question']}")
                        print(f"Positions: YES={pos_1}, NO={pos_2}")
                        
                        # If we have positions in both, merge them to recover USDC
                        if pos_1 > CONSTANTS.MIN_MERGE_SIZE and pos_2 > CONSTANTS.MIN_MERGE_SIZE:
                            client = global_state.client
                            amount_to_merge = min(pos_1, pos_2)
                            
                            # Get exact position sizes from blockchain for merging
                            pos_1_exact = client.get_position(token1)[0]
                            pos_2_exact = client.get_position(token2)[0]
                            amount_to_merge_exact = min(pos_1_exact, pos_2_exact)
                            scaled_amt = amount_to_merge_exact / 10**6
                            
                            if scaled_amt > CONSTANTS.MIN_MERGE_SIZE:
                                print(f"Merging {scaled_amt} tokens in expired market")
                                client.merge_positions(amount_to_merge_exact, market_row['condition_id'], market_row['neg_risk'] == 'TRUE')
                                # Update our local position tracking
                                set_position(token1, 'SELL', scaled_amt, 0, 'merge')
                                set_position(token2, 'SELL', scaled_amt, 0, 'merge')
        except Exception as e:
            print(f"Error checking expired market: {e}")


def execute_expiration_strategy(market_row, usdc_amount=100):
    """
    Main function to execute the expiration-based strategy for a single market
    """
    print(f"\n--- Processing market: {market_row['question']} ---")
    
    # Check if we should trade this market based on expiration time
    if not should_trade_market(market_row):
        time_to_exp = calculate_expiration_time(market_row)
        print(f"Skipping market - expires in {time_to_exp.total_seconds()/60:.1f} minutes")
        return
    
    # Get current positions for both outcomes
    pos_1 = get_position(market_row['token1'])['size']
    pos_2 = get_position(market_row['token2'])['size']
    
    print(f"Current positions - YES: {pos_1}, NO: {pos_2}")
    
    # If we don't have positions on both sides, create neutral position
    if pos_1 < CONSTANTS.MIN_MERGE_SIZE and pos_2 < CONSTANTS.MIN_MERGE_SIZE:
        print("Creating neutral position...")
        create_neutral_position(market_row, usdc_amount)
    else:
        # Check if we should merge positions based on market clarity near expiration
        if should_merge_position(pos_1, pos_2, market_row):
            print("Market clarity detected, merging positions...")
            client = global_state.client
            amount_to_merge = min(pos_1, pos_2)
            
            if float(amount_to_merge) > CONSTANTS.MIN_MERGE_SIZE:
                # Get exact position sizes from blockchain for merging
                pos_1_exact = client.get_position(market_row['token1'])[0]
                pos_2_exact = client.get_position(market_row['token2'])[0]
                amount_to_merge_exact = min(pos_1_exact, pos_2_exact)
                scaled_amt = amount_to_merge_exact / 10**6
                
                if scaled_amt > CONSTANTS.MIN_MERGE_SIZE:
                    print(f"Merging positions: {scaled_amt} tokens")
                    client.merge_positions(amount_to_merge_exact, market_row['condition_id'], market_row['neg_risk'] == 'TRUE')
                    # Update our local position tracking
                    set_position(market_row['token1'], 'SELL', scaled_amt, 0, 'merge')
                    set_position(market_row['token2'], 'SELL', scaled_amt, 0, 'merge')
                else:
                    print(f"Amount to merge ({scaled_amt}) below minimum merge size ({CONSTANTS.MIN_MERGE_SIZE})")
        else:
            print("Waiting for clearer market conditions near expiration")


async def run_expiration_strategy_cycle():
    """
    Run one cycle of the expiration strategy across all eligible markets
    """
    try:
        # Handle any expired markets first
        handle_expired_markets()
        
        # Get market data from global state
        if global_state.df is None:
            print("No market data available")
            return
        
        # Identify the best markets for expiration strategy
        best_markets = identify_best_markets_for_expiration_strategy(global_state.df)
        
        if len(best_markets) == 0:
            print("No suitable markets found for expiration strategy")
            return
        
        print(f"Found {len(best_markets)} suitable markets for expiration strategy")
        
        # Process each market
        for _, market_row in best_markets.iterrows():
            execute_expiration_strategy(market_row, usdc_amount=100)  # Use $100 per trade
            
            # Small delay between markets to avoid rate limits
            await asyncio.sleep(1)
    
    except Exception as e:
        print(f"Error in expiration strategy cycle: {e}")
        traceback.print_exc()


def run_expiration_strategy():
    """
    Main function to run the expiration strategy continuously
    """
    print("Starting expiration-based trading strategy...")
    
    while True:
        try:
            asyncio.run(run_expiration_strategy_cycle())
            
            # Wait before next cycle (check every minute for new opportunities)
            time.sleep(60)
            
            # Clean up memory
            gc.collect()
            
        except KeyboardInterrupt:
            print("Expiration strategy stopped by user")
            break
        except Exception as e:
            print(f"Error in main expiration strategy loop: {e}")
            traceback.print_exc()
            time.sleep(60)  # Wait before retrying