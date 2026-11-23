
def test_sql_create(test_pyonir_db: PyonirMockDataBaseService):
    email, password = "foo@pyonir.com", "123456"
    test_pyonir_db.build_tables_from_models([MockIdentity, MockAccount, MockAggrIdentity])
    acct_a, idty_a = MockServices.create_account("usera@pyonir.com", "333444ddd")
    acct_b, idty_b = MockServices.create_account("userb@pyonir.com", "222eee444")

    # insert first account
    test_pyonir_db.upsert(acct_a)
    idty_a.account_id = acct_a.id
    test_pyonir_db.upsert(idty_a)

    # insert second account
    test_pyonir_db.upsert(acct_b)
    idty_b.account_id = acct_b.id
    rib = test_pyonir_db.upsert(idty_b)

    aggr_idty_b = MockAggrIdentity(account_id=idty_b.account_id, email=email, password=password)
    raib = test_pyonir_db.upsert(aggr_idty_b)

    pass