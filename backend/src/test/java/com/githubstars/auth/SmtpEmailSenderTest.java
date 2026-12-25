package com.githubstars.auth;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class SmtpEmailSenderTest {
    @Test void requiresConfigurationAndSendsOneRecipientWithLeadingZero() {
        JavaMailSender mail = mock(JavaMailSender.class);
        @SuppressWarnings("unchecked")
        ObjectProvider<JavaMailSender> provider = mock(ObjectProvider.class);
        when(provider.getIfAvailable()).thenReturn(mail);
        var disabled = new SmtpEmailSender(provider, "", "", "", "");
        assertFalse(disabled.configured());
        assertEquals(EmailSender.Result.REJECTED, disabled.send("dev@example.org", "012345", 5));
        verifyNoInteractions(mail);
        var sender = new SmtpEmailSender(provider, "smtp.example.org", "test", "test", "from@example.org");
        assertEquals(EmailSender.Result.ACCEPTED, sender.send("dev@example.org", "012345", 5));
        verify(mail).send(argThat((SimpleMailMessage message) ->
                java.util.Arrays.equals(message.getTo(), new String[]{"dev@example.org"})
                && message.getText().contains("012345") && message.getText().contains("5 分钟")));
    }
}
