package com.githubstars.auth;

import com.tencentcloudapi.sms.v20210111.SmsClient;
import com.tencentcloudapi.sms.v20210111.models.SendSmsRequest;
import com.tencentcloudapi.sms.v20210111.models.SendSmsResponse;
import com.tencentcloudapi.sms.v20210111.models.SendStatus;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.security.SecureRandom;
import java.util.Locale;

import static com.githubstars.auth.SmsSender.Result.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class TencentSmsSenderTest {
    private final String number = "+86" + "13" + "0".repeat(9);
    private final String code = String.format(Locale.ROOT, "%06d", new SecureRandom().nextInt(100_000));
    private final SmsClient sdk = mock(SmsClient.class);
    private final TencentSmsSender sender = new TencentSmsSender(sdk, "app", "sign", "template");

    @Test void preservesLeadingZeroAndChecksIndividualStatus() throws Exception {
        SendSmsResponse response = new SendSmsResponse();
        SendStatus row = new SendStatus();
        row.setPhoneNumber(number);
        row.setCode("Ok");
        response.setSendStatusSet(new SendStatus[]{row});
        when(sdk.SendSms(any())).thenReturn(response);
        assertEquals(ACCEPTED, sender.send(number, code, 5));
        var captured = ArgumentCaptor.forClass(SendSmsRequest.class);
        verify(sdk).SendSms(captured.capture());
        var request = captured.getValue();
        assertTrue(number.equals(request.getPhoneNumberSet()[0]));
        assertTrue(code.equals(request.getTemplateParamSet()[0]));
        assertEquals("5", request.getTemplateParamSet()[1]);
        assertEquals("template", request.getTemplateId());
        assertEquals("app", request.getSmsSdkAppId());
        assertEquals("sign", request.getSignName());
        row.setCode("FailedOperation");
        assertEquals(REJECTED, sender.send(number, code, 5));
        row.setCode("Ok");
        row.setPhoneNumber("other");
        assertEquals(UNKNOWN, sender.send(number, code, 5));
        response.setSendStatusSet(new SendStatus[]{row, row});
        assertEquals(UNKNOWN, sender.send(number, code, 5));
        response.setSendStatusSet(null);
        assertEquals(UNKNOWN, sender.send(number, code, 5));
    }

    @Test void timeoutIsNeverRetried() throws Exception {
        when(sdk.SendSms(any())).thenThrow(new IllegalStateException("private provider failure"));
        assertEquals(UNKNOWN, sender.send(number, code, 5));
        verify(sdk, times(1)).SendSms(any());
    }

    @Test void missingConfigDoesNotCreateAClient() {
        var disabled = new TencentSmsSender("", "", "", "", "", "");
        assertFalse(disabled.configured());
        assertEquals(REJECTED, disabled.send(number, code, 5));
    }
}
