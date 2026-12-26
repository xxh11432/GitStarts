package com.githubstars.controller;

import com.githubstars.dto.Interview.*;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.InterviewService;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
public class InterviewController {
    private final InterviewService interviews;

    public InterviewController(InterviewService interviews) {
        this.interviews = interviews;
    }

    @GetMapping("/interview/banks")
    public List<Bank> banks() {
        return interviews.banks();
    }

    @GetMapping("/interview/banks/{bankId}/questions")
    public List<Question> bankQuestions(@PathVariable String bankId) {
        return interviews.questions(null, bankId, null, null);
    }

    @GetMapping("/interview/questions")
    public List<Question> questions(@RequestParam(required = false) String q,
                                    @RequestParam(required = false) String bankId,
                                    @RequestParam(required = false) String category,
                                    @RequestParam(required = false) String sourceKind) {
        return interviews.questions(q, bankId, category, sourceKind);
    }

    @GetMapping("/me/interview/state")
    public State state(@AuthenticationPrincipal BusinessPrincipal principal) {
        return interviews.state(principal.getUserId());
    }

    @PutMapping("/me/interview/progress/{questionId}")
    public Progress save(@AuthenticationPrincipal BusinessPrincipal principal, @PathVariable String questionId,
                         @RequestBody ProgressRequest request) {
        return interviews.save(principal.getUserId(), questionId, request);
    }

    @PutMapping("/me/interview/last")
    public Last last(@AuthenticationPrincipal BusinessPrincipal principal, @RequestBody Last last) {
        return interviews.saveLast(principal.getUserId(), last);
    }
}
