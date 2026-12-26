package com.githubstars.service;

import com.githubstars.mapper.*;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;

import static org.mockito.Mockito.*;

class AccountServiceTest {
    @Test void removesUserEcosystemDataBeforeDeletingAccount() {
        var users = mock(UserMapper.class);
        var interviews = mock(UserInterviewMapper.class);
        var skills = mock(SkillBookmarkMapper.class);
        var events = mock(ApplicationEventPublisher.class);
        var accounts = new AccountService(users, mock(UserProfileMapper.class), mock(IdeaMapper.class),
                mock(UsageDailyMapper.class), mock(QuotaLedgerMapper.class), mock(FavoriteService.class),
                mock(ComparisonService.class), mock(ConversationService.class), events, interviews, skills);

        accounts.delete(17L);

        var order = inOrder(interviews, skills, users, events);
        order.verify(interviews).deleteProgress(17L);
        order.verify(interviews).deleteState(17L);
        order.verify(skills).deleteByUser(17L);
        order.verify(users).deleteById(17L);
        order.verify(events).publishEvent(new AccountService.AccountDeleted(17L));
    }
}
