import pytest
from scripts.deploy_azure import verify_account, CONTEXT


def test_only_capped_student_account_is_eligible():
    valid = {'state': 'Enabled', 'displayName': 'Azure for Students',
             'subscriptionPolicies': {'quotaId': 'AzureForStudents_2018-06-01', 'spendingLimit': 'On'}}
    verify_account(valid)
    for state in ['Disabled', 'Warned', 'Deleted']:
        with pytest.raises(RuntimeError):
            verify_account({**valid, 'state': state})
    for limit in ['Off', 'CurrentPeriodOff', None]:
        with pytest.raises(RuntimeError):
            verify_account({**valid, 'subscriptionPolicies': {'spendingLimit': limit}})
    with pytest.raises(RuntimeError):
        verify_account({'state': 'Enabled', 'displayName': 'Free Trial',
                        'subscriptionPolicies': {'spendingLimit': 'On', 'quotaId': 'FreeTrial'}})


def test_remote_context_has_only_application_inputs():
    assert all(path not in CONTEXT for path in ['.', '.pilot', 'frontend', '.env', 'models', '.git'])
    assert 'deploy/Dockerfile' in CONTEXT and 'frontend/package-lock.json' in CONTEXT
