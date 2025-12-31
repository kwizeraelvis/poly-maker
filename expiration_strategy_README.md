# Polymarket Expiration Strategy Bot

## Overview

This bot implements the "split and merge" strategy for short-term Bitcoin markets on Polymarket. Instead of traditional market making, it focuses on:

1. **Splitting USDC equally** into YES and NO positions to create neutral exposure
2. **Monitoring markets** that are about to expire (within 15 minutes)
3. **Merging positions** when market clarity emerges near expiration for consistent profits

## Strategy Logic

### Market Selection
- Filters for Bitcoin-related markets with short-term timeframes (15-minute windows)
- Prioritizes markets with good liquidity (low spreads)
- Focuses on markets expiring soon

### Position Management
- Creates neutral positions by splitting USDC equally between YES and NO outcomes
- Monitors market prices for clarity near expiration
- Merges positions when one side becomes clearly dominant (price near 0 or 1)
- Collects winnings from expired markets

### Timing
- Identifies markets expiring within 15 minutes
- Creates neutral positions early in the expiration window
- Merges positions when market clarity emerges (typically 2 minutes before expiration)
- Collects winnings after expiration

## Key Features

### 1. Market Filtering
- Identifies Bitcoin markets with short-term timeframes
- Prioritizes markets with good liquidity
- Sorts by time to expiration (closest first)

### 2. Neutral Position Creation
- Splits USDC equally between YES and NO tokens
- Uses current market prices to determine token quantities
- Maintains zero directional exposure

### 3. Clarity Detection
- Monitors YES and NO token prices for market clarity
- Merges positions when one side clearly dominates
- Avoids unclear markets (waits for expiration if uncertain)

### 4. Risk Management
- Only merges positions above minimum size thresholds
- Avoids unclear markets to prevent losses
- Collects winnings from expired markets

## Usage

### Running the Bot

```bash
# Run the expiration strategy bot
python run_expiration_strategy.py
```

### Configuration

The bot uses the same Google Sheets configuration as the original bot but focuses on Bitcoin markets with short-term timeframes.

## Strategy Philosophy

This approach treats Polymarket as a "collateral engine" rather than a prediction market:

- **No prediction required**: Neutral positions eliminate directional risk
- **Time-based profits**: Consistent gains from market expiration dynamics
- **Low risk**: Avoids unclear markets, only trades when outcome is evident
- **Mathematical edge**: Profits from the structural mechanics of the platform

## Expected Returns

- **Small, consistent gains**: 1-2% per cycle when markets are clear
- **High frequency**: Multiple opportunities per hour in active markets
- **Low volatility**: Avoids unclear markets to maintain consistency
- **Capital efficient**: Recovers USDC collateral through position merging

## Risk Management

- **Minimum position sizes**: Prevents gas-inefficient operations
- **Clarity thresholds**: Only merges when outcome is clear
- **Expiration timing**: Allows for decision-making before final expiration
- **Position monitoring**: Continuously tracks market conditions

## Implementation Details

The strategy leverages the existing infrastructure while replacing the market-making logic with expiration-focused operations:

- **Real-time data**: Uses websockets for live market information
- **Position tracking**: Maintains accurate position records
- **Order management**: Handles position creation and merging
- **Market filtering**: Identifies suitable markets automatically