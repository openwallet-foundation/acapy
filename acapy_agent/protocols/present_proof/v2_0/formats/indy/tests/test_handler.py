from unittest import IsolatedAsyncioTestCase

from .......indy.verifier import IndyVerifier
from .......tests import mock
from .......utils.testing import create_test_profile
from ...handler import V20PresFormatHandlerError
from .. import handler as test_module


class TestIndyPresExchangeHandlerVerify(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.profile = await create_test_profile()
        self.pres_ex_record = mock.MagicMock()
        self.pres_ex_record.pres_request.attachment.return_value = {"identifiers": []}
        self.pres_ex_record.pres.attachment.return_value = {"identifiers": []}

    async def test_verify_pres_without_indy_verifier_raises_clear_error(self):
        handler = test_module.IndyPresExchangeHandler(self.profile)
        with mock.patch.object(
            test_module.IndyPresExchHandler,
            "process_pres_identifiers",
            mock.AsyncMock(return_value=([], [], [], [])),
        ):
            with self.assertRaises(V20PresFormatHandlerError) as ctx:
                await handler.verify_pres(self.pres_ex_record)

        assert "not available for this wallet" in str(ctx.exception)

    async def test_verify_pres_delegates_to_bound_indy_verifier(self):
        verifier = mock.MagicMock(IndyVerifier, autospec=True)
        verifier.verify_presentation = mock.AsyncMock(return_value=(True, []))
        self.profile.context.injector.bind_instance(IndyVerifier, verifier)
        handler = test_module.IndyPresExchangeHandler(self.profile)
        with mock.patch.object(
            test_module.IndyPresExchHandler,
            "process_pres_identifiers",
            mock.AsyncMock(return_value=([], [], [], [])),
        ):
            result = await handler.verify_pres(self.pres_ex_record)

        verifier.verify_presentation.assert_awaited_once()
        assert result.verified == "true"
