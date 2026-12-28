"""Chart of Accounts and account normal-balance metadata."""

from dataclasses import dataclass
from enum import Enum


class AccountType(str, Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    REVENUE = "REVENUE"
    EXPENSE = "EXPENSE"


class NormalBalance(str, Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


@dataclass(frozen=True)
class Account:
    code: str
    account_type: AccountType
    normal_balance: NormalBalance


class ChartOfAccounts:
    def __init__(self, accounts: tuple[Account, ...] | None = None) -> None:
        rows = accounts or (
            Account("CASH", AccountType.ASSET, NormalBalance.DEBIT),
            Account("CASH:AVAILABLE", AccountType.ASSET, NormalBalance.DEBIT),
            Account("ESCROW", AccountType.LIABILITY, NormalBalance.CREDIT),
            Account("ESCROW:ORDER_RESERVE", AccountType.ASSET, NormalBalance.DEBIT),
            Account("PNL_REALIZED", AccountType.REVENUE, NormalBalance.CREDIT),
            Account("FEES", AccountType.EXPENSE, NormalBalance.DEBIT),
            Account("EQUITY", AccountType.EQUITY, NormalBalance.CREDIT),
        )
        codes: set[str] = set()
        for account in rows:
            if not isinstance(account, Account):
                raise ValueError("chart entries must be Account values")
            if not isinstance(account.code, str) or not account.code.strip():
                raise ValueError("account code must be a nonempty string")
            if account.code in codes:
                raise ValueError("account codes must be unique")
            codes.add(account.code)
            if not isinstance(account.account_type, AccountType):
                raise ValueError(f"{account.code} has invalid account type")
            if not isinstance(account.normal_balance, NormalBalance):
                raise ValueError(f"{account.code} has invalid normal balance")
            expected = (NormalBalance.DEBIT if account.account_type in
                        {AccountType.ASSET, AccountType.EXPENSE} else NormalBalance.CREDIT)
            if account.normal_balance is not expected:
                raise ValueError(f"{account.code} has invalid normal balance for {account.account_type.value}")
        self._accounts = {account.code: account for account in rows}

    def get(self, code: str) -> Account | None:
        return self._accounts.get(code)

    def all(self) -> tuple[Account, ...]:
        return tuple(self._accounts[key] for key in sorted(self._accounts))
